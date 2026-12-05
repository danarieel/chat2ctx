"""Best-effort scanner for sensitive data. It emits masked findings only."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist",
    ".ruff_cache", ".pytest_cache", ".mypy_cache",
}
MAX_KEYWORD_BYTES = 1024 * 1024

CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")

SECRET_ASSIGNMENT = re.compile(
    r'''(?i)(?P<key>\b(?:github_token|client_secret|api[_-]?key|apikey|password|passwd|secret|token|пароль)\b)["']?'''
    r'''\s*[:=]\s*(?:"(?P<double>[^"\r\n]+)"|'(?P<single>[^'\r\n]+)'|(?P<bare>[^\s,;}\]]+))'''
)

# Earlier patterns win when spans overlap.
PATTERNS = [
    ("secret_assignment", SECRET_ASSIGNMENT),
    (
        "api_key",
        re.compile(
            r"\b(?:sk-[A-Za-z0-9_-]{20,}|sk_live_[A-Za-z0-9]{16,}"
            r"|gh[opusr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{20,}"
            r"|glpat-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}"
            r"|rk_(?:live|test)_[A-Za-z0-9]{16,}"
            r"|AIza[0-9A-Za-z_-]{35}|ya29\.[0-9A-Za-z_-]{20,}"
            r"|xox[baprs]-[A-Za-z0-9-]{10,})"
        ),
    ),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{12,}={0,2}")),
    (
        "jwt",
        re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
    ),
    (
        "private_key_header",
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----", re.IGNORECASE),
    ),
    ("eth_address", re.compile(r"\b0x[a-fA-F0-9]{40}\b")),
    ("tron_address", re.compile(r"\bT[1-9A-HJ-NP-Za-km-z]{33}\b")),
    (
        "btc_address",
        re.compile(r"\b(?:bc1[a-z0-9]{25,60}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})\b"),
    ),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    (
        "phone",
        re.compile(
            r"(?<![\w+])(?:\+\d{1,3}|8)[\s\-.(]*\d{3}"
            r"[\s\-.)]*\d{3}[\s\-.]*\d{2}[\s\-.]*\d{2}(?!\d)"
        ),
    ),
]

SEED_WORD = re.compile(r"[a-z]{3,8}", re.IGNORECASE)
SEED_LINE = re.compile(r"^[A-Za-z]+(?:[\s,]+[A-Za-z]+)*$")
SEED_LENGTHS = (12, 15, 18, 21, 24)
COMMON_PROSE_WORDS = {
    "and", "are", "because", "before", "between", "but", "can", "could",
    "during", "each", "every", "for", "from", "have", "has", "how", "into",
    "its", "just", "many", "more", "most", "much", "not", "off", "often",
    "only", "other", "our", "over", "per", "same", "should", "since", "some",
    "such", "than", "that", "the", "their", "them", "then", "there", "these",
    "they", "this", "those", "through", "too", "under", "very", "was", "were",
    "what", "when", "where", "which", "while", "who", "why", "will", "with",
    "would", "you", "your",
}


@dataclass
class Finding:
    line: int
    kind: str
    snippet: str
    path: str = ""


@dataclass
class ScanReport:
    """Complete scan outcome, including intentionally skipped and unreadable files."""

    findings: list[Finding] = field(default_factory=list)
    unscanned_files: list[str] = field(default_factory=list)
    binary_files: int = 0


def mask(value: str) -> str:
    """Return a short, non-reversible preview of a detected value."""
    return f"[REDACTED; len={len(value)}]"


def luhn_ok(digits: str) -> bool:
    """Validate a numeric identifier using the Luhn checksum."""
    total = 0
    for index, char in enumerate(reversed(digits)):
        digit = int(char)
        if index % 2:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def load_keywords(path: Path | None) -> list[str]:
    """Load case-insensitive custom terms, ignoring comments and duplicates."""
    if path is None:
        return []
    with path.open("rb") as stream:
        raw = stream.read(MAX_KEYWORD_BYTES + 1)
    if len(raw) > MAX_KEYWORD_BYTES:
        raise ValueError(f"keyword file exceeds the {MAX_KEYWORD_BYTES}-byte limit")
    try:
        contents = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("keyword file is not valid UTF-8") from None

    words: list[str] = []
    seen: set[str] = set()
    for raw_line in contents.splitlines():
        word = raw_line.strip().casefold()
        if word and not word.startswith("#") and word not in seen:
            words.append(word)
            seen.add(word)
    return words


def _keyword_hit(keyword: str, lowered: str, substring: bool) -> bool:
    if substring:
        return keyword in lowered
    return re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", lowered) is not None


def _free(taken: list[tuple[int, int]], span: tuple[int, int]) -> bool:
    return all(span[1] <= start or span[0] >= end for start, end in taken)


def _redact_path(path: str, keywords: Iterable[str] = ()) -> str:
    """Mask common PII, card numbers, and configured keywords in displayed paths."""
    path = CARD.sub(
        lambda match: mask(match.group())
        if luhn_ok(re.sub(r"\D", "", match.group()))
        else match.group(),
        path,
    )
    for _, pattern in PATTERNS:
        path = pattern.sub(lambda match: mask(match.group()), path)
    components = re.split(r"([/\\\\])", path)
    for index, component in enumerate(components):
        if component and any(
            finding.kind == "possible_seed_phrase"
            for finding in scan_text(Path(component).stem)
        ):
            components[index] = mask(component)
    path = "".join(components)
    for keyword in keywords:
        if not keyword:
            continue
        expression = re.escape(str(keyword))
        path = re.sub(
            expression,
            lambda match: mask(match.group()),
            path,
            flags=re.IGNORECASE,
        )
    return re.sub(
        r"[\x00-\x1f\x7f\u0080-\u009f\u2028\u2029\u200b\u202a-\u202e\u2066-\u2069]",
        " ",
        path,
    )


def scan_text(
    text: str, keywords: Iterable[str] = (), substring: bool = False
) -> list[Finding]:
    """Scan text line by line and return findings with masked snippets."""
    findings: list[Finding] = []
    normalized_keywords = [str(word).casefold() for word in keywords if str(word).strip()]

    for line_number, line in enumerate(text.splitlines(), 1):
        taken: list[tuple[int, int]] = []

        for match in CARD.finditer(line):
            digits = re.sub(r"\D", "", match.group())
            if 13 <= len(digits) <= 19 and luhn_ok(digits) and _free(taken, match.span()):
                taken.append(match.span())
                findings.append(Finding(line_number, "card_number", mask(match.group())))

        for kind, pattern in PATTERNS:
            for match in pattern.finditer(line):
                if not _free(taken, match.span()):
                    continue
                taken.append(match.span())
                if kind == "secret_assignment":
                    value = match.group("double") or match.group("single") or match.group("bare")
                    snippet = f"{match.group('key')} {mask(value)}"
                else:
                    snippet = mask(match.group())
                findings.append(Finding(line_number, kind, snippet))

        words = re.findall(r"[A-Za-z]+", line)
        normalized_words = [word.casefold() for word in words]
        if (
            SEED_LINE.fullmatch(line.strip())
            and len(words) in SEED_LENGTHS
            and all(SEED_WORD.fullmatch(word) for word in words)
            and not (set(normalized_words) & COMMON_PROSE_WORDS)
        ):
            findings.append(Finding(line_number, "possible_seed_phrase", f"{len(words)} words"))

        lowered = line.casefold()
        for keyword in normalized_keywords:
            if _keyword_hit(keyword, lowered, substring):
                findings.append(Finding(line_number, "keyword", mask(keyword)))

    return findings


def _iter_scan_entries(
    path: Path,
    exclude: Iterable[str] = (),
    errors: list[str] | None = None,
    keywords: Iterable[str] = (),
) -> Iterator[Path]:
    """Yield eligible entries in deterministic order without following symlinks."""
    skip = SKIP_DIRS | {str(name) for name in exclude}
    if path.name in skip or path.name.endswith(".egg-info"):
        return
    if path.is_file() and not path.is_symlink():
        yield path
        return
    if not path.is_dir() or path.is_symlink():
        return

    def walk(directory: Path) -> Iterator[Path]:
        try:
            with os.scandir(directory) as iterator:
                entries = sorted(iterator, key=lambda entry: entry.name)
        except OSError:
            if errors is not None:
                errors.append(_redact_path(str(directory), keywords))
                return
            raise
        for entry in entries:
            if entry.name in skip or entry.name.endswith(".egg-info"):
                continue
            try:
                if entry.is_symlink():
                    continue
                candidate = Path(entry.path)
                if entry.is_dir(follow_symlinks=False):
                    yield candidate
                    yield from walk(candidate)
                elif entry.is_file(follow_symlinks=False):
                    yield candidate
            except OSError:
                if errors is not None:
                    errors.append(_redact_path(entry.path, keywords))
                    continue
                raise

    yield from walk(path)


def scan_path_report(
    path: str | Path,
    keywords: Iterable[str] = (),
    exclude: Iterable[str] = (),
    substring: bool = False,
) -> ScanReport:
    """Scan a path and report all findings plus files that could not be inspected."""
    root = Path(path)
    normalized_keywords = [str(word).casefold() for word in keywords if str(word).strip()]
    safe_root = _redact_path(str(root), normalized_keywords)
    absolute_root = Path(os.path.abspath(root))
    for component in (absolute_root, *absolute_root.parents):
        if component.is_symlink():
            safe_component = _redact_path(str(component), normalized_keywords)
            raise ValueError(f"refusing to scan through a symbolic link: {safe_component}")
    if not root.exists():
        raise FileNotFoundError(f"scan target does not exist: {safe_root}")
    if not root.is_file() and not root.is_dir():
        raise ValueError(f"not a regular file or directory: {safe_root}")

    report = ScanReport()
    skipped_names = SKIP_DIRS | {str(name) for name in exclude}
    if root.is_dir() and root.name not in skipped_names and not root.name.endswith(".egg-info"):
        root_path = _redact_path(root.name, normalized_keywords)
        for finding in scan_text(root.name, normalized_keywords, substring):
            finding.kind = f"path_{finding.kind}"
            finding.line = 0
            finding.path = root_path
            report.findings.append(finding)

    for entry in _iter_scan_entries(root, exclude, report.unscanned_files, normalized_keywords):
        display_path = entry.name if root.is_file() else str(entry.relative_to(root))
        safe_path = _redact_path(display_path, normalized_keywords)
        name_findings = scan_text(entry.name, normalized_keywords, substring)
        if Path(entry.name).suffix:
            name_findings.extend(
                finding
                for finding in scan_text(Path(entry.name).stem, normalized_keywords, substring)
                if finding.kind == "possible_seed_phrase"
            )
        for finding in name_findings:
            finding.kind = f"path_{finding.kind}"
            finding.line = 0
            finding.path = safe_path
            report.findings.append(finding)

        if entry.is_dir():
            continue
        try:
            with entry.open("rb") as stream:
                header = stream.read(4096)
            if b"\x00" in header:
                report.binary_files += 1
                report.findings.append(
                    Finding(0, "binary_skipped", "content not inspected", safe_path)
                )
                continue
            with entry.open("r", encoding="utf-8", newline="") as stream:
                for line_number, line in enumerate(stream, 1):
                    for finding in scan_text(line, normalized_keywords, substring):
                        finding.line = line_number
                        finding.path = safe_path
                        report.findings.append(finding)
        except UnicodeDecodeError:
            report.unscanned_files.append(f"{safe_path} (not valid UTF-8)")
        except OSError:
            report.unscanned_files.append(f"{safe_path} (I/O error)")

    return report


def scan_path(
    path: str | Path,
    keywords: Iterable[str] = (),
    exclude: Iterable[str] = (),
    substring: bool = False,
) -> list[Finding]:
    """Compatibility wrapper returning findings or raising on an incomplete scan."""
    report = scan_path_report(path, keywords, exclude, substring)
    if report.unscanned_files:
        paths = ", ".join(report.unscanned_files)
        raise ValueError(f"unable to scan path(s): {paths}")
    return report.findings
