"""Parse supported chat exports and write deterministic Markdown files."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Chat:
    id: str
    title: str
    date: str
    messages: list[tuple[str, str]] = field(default_factory=list)


def _role(raw: Any) -> str | None:
    """Normalize known user/assistant role labels; ignore service messages."""
    role = str(raw or "").casefold()
    if role in {"user", "human"}:
        return "user"
    if role in {"assistant", "ai"}:
        return "assistant"
    return None


MAX_EXPORT_BYTES = 100 * 1024 * 1024
MAX_JSON_DEPTH = 1_000


def _check_json_depth(raw: bytes, path: Path) -> None:
    """Reject structurally excessive JSON nesting before invoking the parser."""
    depth = 0
    in_string = False
    escaped = False
    for byte in raw:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:
                escaped = True
            elif byte == 0x22:
                in_string = False
            continue
        if byte == 0x22:
            in_string = True
        elif byte in (0x5B, 0x7B):
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise ValueError(f"JSON nesting is too deep to parse: {path}")
        elif byte in (0x5D, 0x7D):
            depth = max(0, depth - 1)


def _load(path: Path) -> Any:
    """Load bounded UTF-8 JSON and normalize excessive nesting errors."""
    if not path.is_file():
        raise ValueError(f"export input is not a regular file: {path}")
    with path.open("rb") as stream:
        raw = stream.read(MAX_EXPORT_BYTES + 1)
    if len(raw) > MAX_EXPORT_BYTES:
        raise ValueError(f"export exceeds the {MAX_EXPORT_BYTES}-byte limit: {path}")
    _check_json_depth(raw, path)
    try:
        return json.loads(raw.decode("utf-8"))
    except RecursionError as error:
        raise ValueError(f"JSON nesting is too deep to parse: {path}") from error


def _iso_date(value: Any) -> str:
    """Return a validated ISO date or the explicit unknown-date sentinel."""
    if not isinstance(value, str) or not value.strip():
        return "0000-00-00"
    normalized = value.strip()
    try:
        parsed = dt.datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError:
        try:
            return dt.date.fromisoformat(normalized[:10]).isoformat()
        except ValueError:
            return "0000-00-00"
    return parsed.date().isoformat()


def _timestamp_date(value: Any) -> str:
    """Convert a Unix timestamp safely, including zero and invalid values."""
    if value is None:
        return "0000-00-00"
    try:
        return dt.datetime.fromtimestamp(float(value), dt.timezone.utc).date().isoformat()
    except (OverflowError, OSError, TypeError, ValueError):
        return "0000-00-00"


def _ts_key(value: Any) -> tuple[int, Any]:
    """Normalize Mongo-style, numeric, and ISO timestamps for stable sorting."""
    while isinstance(value, dict):
        if "$date" in value:
            value = value["$date"]
        elif "$numberLong" in value:
            value = value["$numberLong"]
        elif value:
            value = next(iter(value.values()))
        else:
            return (2, "")
    try:
        return (0, float(value))
    except (TypeError, ValueError):
        return (1, str(value or ""))


def _text_parts(parts: Any) -> str:
    if not isinstance(parts, list):
        return ""
    return "\n".join(part for part in parts if isinstance(part, str)).strip()


def parse_chatgpt(src) -> Iterator[Chat]:
    """Parse ChatGPT exports, following only each conversation's current branch."""
    source = Path(src)
    files = sorted(source.glob("conversations*.json")) if source.is_dir() else [source]
    if not files:
        raise FileNotFoundError(f"no conversations*.json in {source}")

    for file_path in files:
        payload = _load(file_path)
        if not isinstance(payload, list):
            raise ValueError(f"expected a JSON array in {file_path}")

        for conversation in payload:
            if not isinstance(conversation, dict):
                continue
            nodes = conversation.get("mapping")
            if not isinstance(nodes, dict):
                continue

            chain: list[dict[str, Any]] = []
            seen: set[str] = set()
            node_id = conversation.get("current_node")
            while isinstance(node_id, str) and node_id in nodes and node_id not in seen:
                seen.add(node_id)
                node = nodes[node_id]
                if not isinstance(node, dict):
                    break
                chain.append(node)
                node_id = node.get("parent")

            messages: list[tuple[str, str]] = []
            for node in reversed(chain):
                message = node.get("message")
                if not isinstance(message, dict):
                    continue
                author = message.get("author")
                role = _role(author.get("role") if isinstance(author, dict) else None)
                content = message.get("content")
                parts = content.get("parts") if isinstance(content, dict) else None
                text = _text_parts(parts)
                if role and text:
                    messages.append((role, text))

            yield Chat(
                str(conversation.get("conversation_id") or conversation.get("id") or ""),
                str(conversation.get("title") or ""),
                _timestamp_date(conversation.get("create_time")),
                messages,
            )


def parse_claude(src) -> Iterator[Chat]:
    """Parse Claude's conversations.json export."""
    path = Path(src)
    if path.is_dir():
        path = path / "conversations.json"
    payload = _load(path)
    if not isinstance(payload, list):
        raise ValueError(f"expected a JSON array in {path}")

    for conversation in payload:
        if not isinstance(conversation, dict):
            continue
        messages: list[tuple[str, str]] = []
        raw_messages = conversation.get("chat_messages")
        if not isinstance(raw_messages, list):
            raw_messages = []

        for message in raw_messages:
            if not isinstance(message, dict):
                continue
            role = _role(message.get("sender"))
            raw_text = message.get("text")
            text = raw_text.strip() if isinstance(raw_text, str) else ""
            if not text:
                blocks = message.get("content")
                if isinstance(blocks, list):
                    text = "\n".join(
                        block.get("text", "")
                        for block in blocks
                        if isinstance(block, dict)
                        and block.get("type") == "text"
                        and isinstance(block.get("text"), str)
                    ).strip()
            if role and text:
                messages.append((role, text))

        yield Chat(
            str(conversation.get("uuid") or ""),
            str(conversation.get("name") or ""),
            _iso_date(conversation.get("created_at")),
            messages,
        )


def parse_grok(src) -> Iterator[Chat]:
    """Parse Grok's prod-grok-backend.json export."""
    path = Path(src)
    if path.is_dir():
        found = sorted(path.rglob("prod-grok-backend.json"))
        if not found:
            raise FileNotFoundError(f"prod-grok-backend.json not found under {path}")
        path = found[0]

    payload = _load(path)
    if not isinstance(payload, dict):
        raise ValueError(f"expected a JSON object in {path}")
    conversations = payload.get("conversations")
    if not isinstance(conversations, list):
        raise ValueError(f"missing conversations array in {path}")

    for item in conversations:
        if not isinstance(item, dict):
            continue
        conversation = item.get("conversation")
        if not isinstance(conversation, dict):
            conversation = {}

        responses = item.get("responses")
        if not isinstance(responses, list):
            responses = []
        valid_responses = [
            response["response"]
            for response in responses
            if isinstance(response, dict) and isinstance(response.get("response"), dict)
        ]
        valid_responses.sort(key=lambda response: _ts_key(response.get("create_time")))

        messages: list[tuple[str, str]] = []
        for response in valid_responses:
            role = _role(response.get("sender"))
            text = response.get("message")
            if role and isinstance(text, str) and text.strip():
                messages.append((role, text.strip()))

        yield Chat(
            str(conversation.get("id") or ""),
            str(conversation.get("title") or ""),
            _iso_date(conversation.get("create_time")),
            messages,
        )


PARSERS = {"chatgpt": parse_chatgpt, "claude": parse_claude, "grok": parse_grok}


def _safe(value: str, limit: int = 50) -> str:
    """Make a portable, single-component filename fragment."""
    value = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", value).strip(" .")
    value = re.sub(r"\s+", " ", value)
    return (value or "untitled")[:limit].strip(" .") or "untitled"


def _markdown_title(value: str) -> str:
    """Keep titles on one Markdown heading line and escape formatting syntax."""
    title = re.sub(r"\s+", " ", value).strip() or "untitled"
    return re.sub(r"([\\*_{}\[\]()#+.!|>])", r"\\\1", title)


def _valid_date(value: str) -> str:
    try:
        return dt.date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return "0000-00-00"


def write_markdown(chats: Iterable[Chat], outdir) -> tuple[int, int]:
    """Write one Markdown file per non-empty chat without intra-run collisions."""
    output_dir = Path(os.path.abspath(outdir))
    for component in (output_dir, *output_dir.parents):
        if component.is_symlink():
            raise ValueError("refusing to write through a symbolic-link output path")
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    written = skipped = 0
    used_names: set[str] = set()

    for chat in chats:
        valid_messages = [
            (normalized_role, message_text.strip())
            for role, message_text in chat.messages
            if (normalized_role := _role(role)) and message_text.strip()
        ]
        if not valid_messages:
            skipped += 1
            continue

        date = _valid_date(chat.date)
        title = _safe(chat.title)
        identifier = _safe(chat.id[:8], limit=8)
        base_name = f"{date}_{title}_{identifier}"
        suffix = 1

        lines = [f"# {_markdown_title(chat.title)}", "", f"_date: {date}_", ""]
        for role, message_text in valid_messages:
            lines.extend([f"**{role}:**", message_text, ""])
        rendered = "\n".join(lines)

        while True:
            candidate = (
                f"{base_name}.md" if suffix == 1 else f"{base_name}_{suffix}.md"
            )
            if candidate.casefold() in used_names:
                suffix += 1
                continue
            try:
                descriptor = os.open(
                    output_dir / candidate,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                    0o600,
                )
                with os.fdopen(
                    descriptor, "w", encoding="utf-8", newline="\n"
                ) as stream:
                    stream.write(rendered)
            except FileExistsError:
                suffix += 1
                continue
            used_names.add(candidate.casefold())
            break
        written += 1

    return written, skipped
