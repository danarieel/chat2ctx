import json
from pathlib import Path

import pytest

from chat2ctx.cli import main
from chat2ctx.converters import (
    Chat,
    parse_chatgpt,
    parse_claude,
    parse_grok,
    write_markdown,
)

FIX = Path(__file__).resolve().parent.parent / "sample"


def test_chatgpt_follows_current_branch():
    chats = list(parse_chatgpt(FIX / "chatgpt"))
    assert len(chats) == 1
    assert chats[0].date == "2025-10-09"
    assert chats[0].messages == [
        ("user", "Hello, how do I list files?"),
        ("assistant", "Use ls."),
    ]


def test_chatgpt_rejects_broken_current_node_reference(tmp_path):
    source = tmp_path / "conversations-000.json"
    source.write_text(
        json.dumps([{
            "id": "test",
            "create_time": 1e100,
            "current_node": "missing",
            "mapping": {},
        }]),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="missing mapping node"):
        list(parse_chatgpt(source))


def test_chatgpt_preserves_invalid_timestamp_sentinel(tmp_path):
    source = tmp_path / "conversations-000.json"
    source.write_text(
        json.dumps([{
            "id": "test",
            "create_time": 1e100,
            "current_node": None,
            "mapping": {},
            "future_unknown_field": {"kept": True},
        }]),
        encoding="utf-8",
    )

    chat = next(parse_chatgpt(source))
    assert chat.date == "0000-00-00"
    assert chat.messages == []


def test_claude_reads_content_blocks_and_skips_empty():
    chat = next(parse_claude(FIX / "claude"))
    assert chat.date == "2026-01-02"
    assert chat.messages == [("user", "What is cron?"), ("assistant", "A job scheduler.")]


def test_claude_ignores_unknown_roles(tmp_path):
    source = tmp_path / "conversations.json"
    source.write_text(
        json.dumps([{
            "chat_messages": [
                {"sender": "system", "text": "internal"},
                {"sender": "assistant", "text": "visible"},
            ],
        }]),
        encoding="utf-8",
    )
    assert next(parse_claude(source)).messages == [("assistant", "visible")]


def test_grok_sorts_by_time_and_finds_file_in_folder():
    chat = next(parse_grok(FIX / "grok"))
    assert chat.messages == [("user", "Why write tests?"), ("assistant", "Because of tests.")]


def test_grok_rejects_malformed_response_records(tmp_path):
    source = tmp_path / "prod-grok-backend.json"
    source.write_text(
        json.dumps({"conversations": [{"conversation": {}, "responses": [None, {}]}]}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="response record"):
        list(parse_grok(source))


def test_parsers_reject_wrong_top_level_shapes(tmp_path):
    source = tmp_path / "conversations.json"
    source.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError):
        list(parse_claude(source))


def test_write_markdown_names_skips_empty_and_avoids_collisions(tmp_path):
    chats = [
        Chat("abcdef12-1111", "a/b:c", "2026-01-02", [("user", "hi")]),
        Chat("zzzz", "empty", "2026-01-02", []),
        Chat("abcdef12-2222", "a/b:c", "2026-01-02", [("assistant", "hello")]),
    ]
    written, skipped = write_markdown(chats, tmp_path)
    assert (written, skipped) == (2, 1)
    files = sorted(tmp_path.glob("*.md"))
    assert len(files) == 2
    assert files[0].name == "2026-01-02_a b c_abcdef12.md"
    assert files[1].name == "2026-01-02_a b c_abcdef12_2.md"
    assert "**user:**\nhi" in files[0].read_text(encoding="utf-8")


def test_write_markdown_escapes_title_newlines_and_markdown(tmp_path):
    chat = Chat("id", "# title\n**injected**", "bad-date", [("user", "hello")])
    write_markdown([chat], tmp_path)
    output = next(tmp_path.glob("*.md")).read_text(encoding="utf-8")
    assert output.startswith("# \\# title \\*\\*injected\\*\\*")
    assert "_date: 0000-00-00_" in output


def test_cli_convert(tmp_path):
    output = tmp_path / "out"
    assert main(["convert", "claude", str(FIX / "claude"), "-o", str(output)]) == 0
    assert len(list(output.glob("*.md"))) == 1


def test_write_markdown_never_overwrites_existing_files(tmp_path):
    existing = tmp_path / "2026-01-02_chat_abcdef12.md"
    existing.write_text("keep existing data", encoding="utf-8")
    chat = Chat("abcdef12-1111", "chat", "2026-01-02", [("user", "new data")])

    assert write_markdown([chat], tmp_path) == (1, 0)
    assert existing.read_text(encoding="utf-8") == "keep existing data"
    assert (tmp_path / "2026-01-02_chat_abcdef12_2.md").exists()


def test_write_markdown_does_not_follow_existing_symlink(tmp_path):
    target = tmp_path / "outside.txt"
    target.write_text("keep outside data", encoding="utf-8")
    link = tmp_path / "2026-01-02_chat_abcdef12.md"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks are unavailable on this platform")

    chat = Chat("abcdef12-1111", "chat", "2026-01-02", [("user", "new data")])
    assert write_markdown([chat], tmp_path) == (1, 0)
    assert target.read_text(encoding="utf-8") == "keep outside data"
    assert link.is_symlink()
    assert (tmp_path / "2026-01-02_chat_abcdef12_2.md").exists()


def test_parser_rejects_oversized_exports(tmp_path, monkeypatch):
    import chat2ctx.converters as converters

    source = tmp_path / "large.json"
    source.write_text('{"conversations": []}', encoding="utf-8")
    monkeypatch.setattr(converters, "MAX_EXPORT_BYTES", 8)

    with pytest.raises(ValueError, match="export exceeds"):
        list(parse_claude(source))


def test_parser_normalizes_excessive_json_nesting(tmp_path):
    source = tmp_path / "deep.json"
    source.write_text("[" * 1500 + "0" + "]" * 1500, encoding="utf-8")

    with pytest.raises(ValueError, match="nesting is too deep"):
        list(parse_claude(source))


def test_parsers_reject_malformed_records_without_silent_data_loss(tmp_path):
    claude_source = tmp_path / "conversations.json"
    claude_source.write_text(
        json.dumps([{"chat_messages": [{"sender": "human", "text": 123}]}]),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="text must be a string"):
        list(parse_claude(claude_source))

    grok_source = tmp_path / "prod-grok-backend.json"
    grok_source.write_text(
        json.dumps({
            "conversations": [{
                "responses": [{
                    "response": {"sender": "ASSISTANT", "message": ["unexpected"]}
                }]
            }]
        }),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="message must be a string"):
        list(parse_grok(grok_source))

    chatgpt_source = tmp_path / "chatgpt.json"
    chatgpt_source.write_text(
        json.dumps([{
            "current_node": "n1",
            "mapping": {
                "n1": {
                    "parent": None,
                    "message": {
                        "author": {"role": "user"},
                        "content": {"parts": ["visible", {"image": "unsupported"}]},
                    },
                }
            },
        }]),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unsupported non-text content"):
        list(parse_chatgpt(chatgpt_source))


def test_parsers_ignore_unknown_fields_without_losing_known_messages(tmp_path):
    chatgpt_source = tmp_path / "chatgpt.json"
    chatgpt_source.write_text(
        json.dumps([{
            "id": "chat",
            "title": "Unicode 日本語",
            "current_node": "n1",
            "unknown_future_field": {"value": "ignored"},
            "mapping": {
                "n1": {
                    "parent": None,
                    "message": {
                        "author": {"role": "user"},
                        "content": {"parts": ["Привет\\n世界 😀"]},
                        "unknown_message_field": True,
                    },
                }
            },
        }]),
        encoding="utf-8",
    )

    chat = next(parse_chatgpt(chatgpt_source))
    assert chat.title == "Unicode 日本語"
    assert chat.messages == [("user", "Привет\\n世界 😀")]


def test_generated_exports_use_restrictive_permissions(tmp_path):
    import os
    import stat

    if os.name != "posix":
        pytest.skip("POSIX permission bits are not portable")

    output = tmp_path / "private-export"
    chat = Chat("secure001", "private", "2026-01-02", [("user", "private text")])
    assert write_markdown([chat], output) == (1, 0)

    generated = next(output.glob("*.md"))
    assert stat.S_IMODE(output.stat().st_mode) == 0o700
    assert stat.S_IMODE(generated.stat().st_mode) == 0o600

def test_write_markdown_rejects_symlink_output_directory(tmp_path):
    target = tmp_path / "outside"
    target.mkdir()
    link = tmp_path / "output-link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks are unavailable on this platform")

    chat = Chat("secure001", "private", "2026-01-02", [("user", "private text")])
    with pytest.raises(ValueError, match="symbolic-link output path"):
        write_markdown([chat], link)
    assert list(target.iterdir()) == []

def test_write_markdown_rejects_symlink_ancestor_directory(tmp_path):
    target = tmp_path / "outside"
    target.mkdir()
    link = tmp_path / "parent-link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks are unavailable on this platform")

    chat = Chat("secure002", "private", "2026-01-02", [("user", "private text")])
    with pytest.raises(ValueError, match="symbolic-link output path"):
        write_markdown([chat], link / "nested")
    assert list(target.iterdir()) == []




@pytest.mark.parametrize("contents", ["", "{", "{invalid json}"])
def test_claude_rejects_empty_and_malformed_json(tmp_path, contents):
    source = tmp_path / "conversations.json"
    source.write_text(contents, encoding="utf-8")

    with pytest.raises(ValueError):
        list(parse_claude(source))


def test_chatgpt_preserves_duplicate_messages_and_unicode_path(tmp_path):
    source = tmp_path / "переписки-日本語.json"
    source.write_text(
        json.dumps([{
            "id": "duplicate-chat",
            "title": "Привет 🌍",
            "current_node": "n2",
            "mapping": {
                "n0": {"parent": None, "message": None},
                "n1": {
                    "parent": "n0",
                    "message": {
                        "author": {"role": "user"},
                        "content": {"parts": ["same message"]},
                    },
                },
                "n2": {
                    "parent": "n1",
                    "message": {
                        "author": {"role": "assistant"},
                        "content": {"parts": ["same message"]},
                    },
                },
            },
        }]),
        encoding="utf-8",
    )

    chat = next(parse_chatgpt(source))
    assert chat.title == "Привет 🌍"
    assert chat.messages == [
        ("user", "same message"),
        ("assistant", "same message"),
    ]


def test_cli_help_version_and_stderr_separation(tmp_path, capsys):
    with pytest.raises(SystemExit) as help_result:
        main(["--help"])
    assert help_result.value.code == 0
    assert "convert" in capsys.readouterr().out

    with pytest.raises(SystemExit) as version_result:
        main(["--version"])
    assert version_result.value.code == 0
    assert "chat2ctx" in capsys.readouterr().out

    source = tmp_path / "dirty.txt"
    source.write_text("alice@example.org", encoding="utf-8")
    assert main(["scan", str(source)]) == 1
    captured = capsys.readouterr()
    assert "email" in captured.out
    assert "findings: 1" in captured.err


def test_cli_convert_reports_malformed_input_as_usage_error(tmp_path, capsys):
    source = tmp_path / "conversations.json"
    source.write_text("{", encoding="utf-8")

    with pytest.raises(SystemExit) as result:
        main(["convert", "claude", str(source), "-o", str(tmp_path / "out")])

    assert result.value.code == 2
    captured = capsys.readouterr()
    assert "usage:" in captured.err
    assert "Traceback" not in captured.err
