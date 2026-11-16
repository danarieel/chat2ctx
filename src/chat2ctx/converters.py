"""Parse official chat exports (ChatGPT, Claude, Grok) and write them as Markdown."""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Chat:
    id: str
    title: str
    date: str  # YYYY-MM-DD, "0000-00-00" if unknown
    messages: list[tuple[str, str]] = field(default_factory=list)


def _role(raw: str | None) -> str:
    return "user" if (raw or "").lower() in ("user", "human") else "assistant"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _iso_date(value) -> str:
    if isinstance(value, str) and re.match(r"\d{4}-\d{2}-\d{2}", value):
        return value[:10]
    return "0000-00-00"


def _ts_key(value):
    """Sort key for timestamps: Mongo-style {"$date": ...}, numbers or ISO strings."""
    while isinstance(value, dict) and value:
        value = next(iter(value.values()))
    try:
        return (0, float(value))
    except (TypeError, ValueError):
        return (1, str(value))


def parse_chatgpt(src) -> Iterator[Chat]:
    """ChatGPT export: a folder with conversations*.json, or one such file.

    Every conversation is a tree (regenerated answers create branches).
    We follow the path from `current_node` up to the root: the branch you actually saw.
    """
    src = Path(src)
    files = sorted(src.glob("conversations*.json")) if src.is_dir() else [src]
    if not files:
        raise FileNotFoundError(f"no conversations*.json in {src}")
    for fp in files:
        for conv in _load(fp):
            nodes = conv.get("mapping", {})
            chain, seen = [], set()
            node = conv.get("current_node")
            while node and node in nodes and node not in seen:
                seen.add(node)
                chain.append(nodes[node])
                node = nodes[node].get("parent")
            messages = []
            for item in reversed(chain):
                msg = item.get("message")
                if not msg:
                    continue
                role = (msg.get("author") or {}).get("role")
                if role not in ("user", "assistant"):
                    continue
                parts = (msg.get("content") or {}).get("parts") or []
                text = "\n".join(p for p in parts if isinstance(p, str)).strip()
                if text:
                    messages.append((role, text))
            ts = conv.get("create_time")
            date = (
                dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%d")
                if ts
                else "0000-00-00"
            )
            yield Chat(
                conv.get("conversation_id") or conv.get("id") or "",
                conv.get("title") or "",
                date,
                messages,
            )


def parse_claude(src) -> Iterator[Chat]:
    """Claude export: conversations.json (or the folder that contains it)."""
    path = Path(src)
    if path.is_dir():
        path = path / "conversations.json"
    for conv in _load(path):
        messages = []
        for msg in conv.get("chat_messages", []):
            text = (msg.get("text") or "").strip()
            if not text:
                blocks = [
                    b
                    for b in msg.get("content", [])
                    if isinstance(b, dict) and b.get("type") == "text"
                ]
                text = "\n".join(b.get("text", "") for b in blocks).strip()
            if text:
                messages.append((_role(msg.get("sender")), text))
        yield Chat(
            conv.get("uuid", ""),
            conv.get("name") or "",
            _iso_date(conv.get("created_at")),
            messages,
        )


def parse_grok(src) -> Iterator[Chat]:
    """Grok export: prod-grok-backend.json (or the export folder, searched recursively)."""
    path = Path(src)
    if path.is_dir():
        found = sorted(path.rglob("prod-grok-backend.json"))
        if not found:
            raise FileNotFoundError(f"prod-grok-backend.json not found under {path}")
        path = found[0]
    for item in _load(path).get("conversations", []):
        conv = item.get("conversation", {})
        responses = [r["response"] for r in item.get("responses", []) if "response" in r]
        responses.sort(key=lambda r: _ts_key(r.get("create_time")))
        messages = [
            (_role(r.get("sender")), (r.get("message") or "").strip())
            for r in responses
            if (r.get("message") or "").strip()
        ]
        yield Chat(
            conv.get("id", ""),
            conv.get("title") or "",
            _iso_date(conv.get("create_time")),
            messages,
        )


PARSERS = {"chatgpt": parse_chatgpt, "claude": parse_claude, "grok": parse_grok}


def _safe(name: str, limit: int = 50) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name).strip(" .")
    return (name or "untitled")[:limit].strip(" .") or "untitled"


def write_markdown(chats: Iterable[Chat], outdir) -> tuple[int, int]:
    """Write one .md file per chat. Returns (written, skipped_empty)."""
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    written = skipped = 0
    for chat in chats:
        if not chat.messages:
            skipped += 1
            continue
        name = f"{chat.date}_{_safe(chat.title)}_{chat.id[:8]}.md"
        lines = [f"# {chat.title or 'untitled'}", "", f"_date: {chat.date}_", ""]
        for role, text in chat.messages:
            lines += [f"**{role}:**", text, ""]
        (out / name).write_text("\n".join(lines), encoding="utf-8")
        written += 1
    return written, skipped
