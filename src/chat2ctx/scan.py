"""Best-effort scanner for sensitive data. It prints masked snippets only."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".ruff_cache", ".pytest_cache"}
MAX_BYTES = 10 * 1024 * 1024

CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")

# Order matters: earlier matches win when spans overlap.
PATTERNS = [
    (
        "api_key",
        re.compile(
            r"\b(?:sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{36}|AKIA[0-9A-Z]{16}"
            r"|xox[baprs]-[A-Za-z0-9-]{10,})"
        ),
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
            r"(?<![\w+])(?:\+\d{1,3}|8)[\s\-.(]*\d{3}[\s\-.)]*\d{3}[\s\-.]*\d{2}[\s\-.]*\d{2}(?!\d)"
        ),
    ),
    (
        "secret_assignment",
        re.compile(r"(?i)\b(?:password|passwd|secret|token|пароль)\b\s*[:=]\s*\S{4,}"),
    ),
]

SEED_WORD = re.compile(r"[a-z]{3,8}")
SEED_LENGTHS = (12, 15, 18, 21, 24)


@dataclass
class Finding:
    line: int
    kind: str
    snippet: str
    path: str = ""


def mask(value: str) -> str:
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:2]}...{value[-2:]} (len {len(value)})"


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def load_keywords(path: Path | None) -> list[str]:
    if path is None:
        return []
    words = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            words.append(line.lower())
    return words


def _keyword_hit(kw: str, lowered: str, substring: bool) -> bool:
    if substring:
        return kw in lowered
    return re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", lowered) is not None


def _free(taken: list[tuple[int, int]], span: tuple[int, int]) -> bool:
    return all(span[1] <= a or span[0] >= b for a, b in taken)


def scan_text(text: str, keywords=(), substring: bool = False) -> list[Finding]:
    findings: list[Finding] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        taken: list[tuple[int, int]] = []

        for m in CARD.finditer(line):
            digits = re.sub(r"\D", "", m.group())
            if 13 <= len(digits) <= 19 and luhn_ok(digits) and _free(taken, m.span()):
                taken.append(m.span())
                findings.append(Finding(lineno, "card_number", mask(m.group())))

        for kind, rx in PATTERNS:
            for m in rx.finditer(line):
                if _free(taken, m.span()):
                    taken.append(m.span())
                    findings.append(Finding(lineno, kind, mask(m.group())))

        words = line.split()
        if len(words) in SEED_LENGTHS and all(SEED_WORD.fullmatch(w) for w in words):
            findings.append(Finding(lineno, "possible_seed_phrase", f"{len(words)} words"))

        lowered = line.lower()
        for kw in keywords:
            if _keyword_hit(kw, lowered, substring):
                findings.append(Finding(lineno, "keyword", kw))
    return findings


def _iter_files(path: Path, exclude=()):
    if path.is_file():
        yield path
        return
    skip = SKIP_DIRS | set(exclude)
    for p in sorted(path.rglob("*")):
        if p.is_file() and not (set(p.relative_to(path).parts) & skip):
            yield p


def scan_path(path, keywords=(), exclude=(), substring: bool = False) -> list[Finding]:
    """Scan a file or folder. `exclude` holds folder/file names to skip anywhere in the tree."""
    results: list[Finding] = []
    for fp in _iter_files(Path(path), exclude):
        if fp.stat().st_size > MAX_BYTES:
            continue
        data = fp.read_bytes()
        if b"\0" in data[:4096]:
            continue
        for f in scan_text(data.decode("utf-8", errors="ignore"), keywords, substring):
            f.path = str(fp)
            results.append(f)
    return results
