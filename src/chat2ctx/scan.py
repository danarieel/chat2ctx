"""Best-effort scanner for sensitive data. It emits masked findings only."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist",
    ".ruff_cache", ".pytest_cache", ".mypy_cache",
}
MAX_BYTES = 10 * 1024 * 1024
MAX_KEYWORD_BYTES = 1024 * 1024

CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")

# Earlier patterns win when spans overlap.
PATTERNS = [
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
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    ),
    (
        "private_key_header",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----"),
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
    (
        "secret_assignment",
        re.compile(
            r"(?i)\b(?:password|passwd|secret|token|пароль)\b\s*[:=]\s*\S{4,}"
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
                if _free(taken, match.span()):
                    taken.append(match.span())
                    findings.append(Finding(line_number, kind, mask(match.group())))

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


def _iter_scan_entries(path: Path, exclude: Iterable[str] = ()) -> Iterator[Path]:
    """Yield eligible entries in deterministic order without following symlinks."""
    skip = SKIP_DIRS | {str(name) for name in exclude}
    if path.name in skip or path.name.endswith(".egg-info"):
        return
    if path.is_file() and not path.is_symlink():
        yield path
        return
    if not path.is_dir() or path.is_symlink():
        return

    def walk(directory: Path):
        with os.scandir(directory) as iterator:
            entries = sorted(iterator, key=lambda entry: entry.name)
        for entry in entries:
            if entry.name in skip or entry.name.endswith(".egg-info"):
                continue
            if entry.is_symlink():
                continue
            candidate = Path(entry.path)
            if entry.is_dir(follow_symlinks=False):
                yield candidate
                yield from walk(candidate)
            elif entry.is_file(follow_symlinks=False):
                yield candidate

    yield from walk(path)


def scan_path(
    path: str | Path,
    keywords: Iterable[str] = (),
    exclude: Iterable[str] = (),
    substring: bool = False,
) -> list[Finding]:
    """Scan a file or directory; displayed paths are relative and PII-redacted."""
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
    results: list[Finding] = []
    skipped_names = SKIP_DIRS | {str(name) for name in exclude}
    if (
        root.is_dir()
        and root.name not in skipped_names
        and not root.name.endswith(".egg-info")
    ):
        root_path = _redact_path(root.name, normalized_keywords)
        for finding in scan_text(root.name, normalized_keywords, substring):
            finding.kind = f"path_{finding.kind}"
            finding.line = 0
            finding.path = root_path
            results.append(finding)

    try:
        for entry in _iter_scan_entries(root, exclude):
            display_path = entry.name if root.is_file() else str(entry.relative_to(root))
            safe_path = _redact_path(display_path, normalized_keywords)
            name_findings = scan_text(entry.name, normalized_keywords, substring)
            if Path(entry.name).suffix:
                name_findings.extend(
                    finding
                    for finding in scan_text(
                        Path(entry.name).stem, normalized_keywords, substring
                    )
                    if finding.kind == "possible_seed_phrase"
                )
            for finding in name_findings:
                finding.kind = f"path_{finding.kind}"
                finding.line = 0
                finding.path = safe_path
                results.append(finding)

            if not entry.is_file():
                continue
            with entry.open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError(f"file exceeds the {MAX_BYTES}-byte scan limit: {safe_path}")
            if b"\x00" in data[:4096]:
                results.append(Finding(0, "binary_skipped", "content not inspected", safe_path))
                continue
            try:
                decoded = data.decode("utf-8")
            except UnicodeDecodeError:
                raise ValueError(
                    f"file is not valid UTF-8; refusing to scan: {safe_path}"
                ) from None
            for finding in scan_text(decoded, normalized_keywords, substring):
                finding.path = safe_path
                results.append(finding)
    except OSError as error:
        safe_error_path = _redact_path(str(error.filename or root), normalized_keywords)
        raise ValueError(f"unable to scan path: {safe_error_path}") from None
    return results
