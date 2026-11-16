from pathlib import Path

from chat2ctx.cli import main
from chat2ctx.converters import Chat, parse_chatgpt, parse_claude, parse_grok, write_markdown

FIX = Path(__file__).resolve().parent.parent / "sample"


def test_chatgpt_follows_current_branch():
    chats = list(parse_chatgpt(FIX / "chatgpt"))
    assert len(chats) == 1
    assert chats[0].date == "2025-10-09"
    assert chats[0].messages == [
        ("user", "Hello, how do I list files?"),
        ("assistant", "Use ls."),
    ]


def test_claude_reads_content_blocks_and_skips_empty():
    chat = next(parse_claude(FIX / "claude"))
    assert chat.date == "2026-01-02"
    assert chat.messages == [("user", "What is cron?"), ("assistant", "A job scheduler.")]


def test_grok_sorts_by_time_and_finds_file_in_folder():
    chat = next(parse_grok(FIX / "grok"))
    assert chat.messages == [("user", "Why write tests?"), ("assistant", "Because of tests.")]


def test_write_markdown_names_and_skips_empty(tmp_path):
    chats = [
        Chat("abcdef1234", "a/b:c", "2026-01-02", [("user", "hi")]),
        Chat("zzzz", "empty", "2026-01-02", []),
    ]
    written, skipped = write_markdown(chats, tmp_path)
    assert (written, skipped) == (1, 1)
    files = list(tmp_path.glob("*.md"))
    assert len(files) == 1
    assert files[0].name == "2026-01-02_a b c_abcdef12.md"
    assert "**user:**\nhi" in files[0].read_text(encoding="utf-8")


def test_cli_convert(tmp_path):
    out = tmp_path / "out"
    assert main(["convert", "claude", str(FIX / "claude"), "-o", str(out)]) == 0
    assert len(list(out.glob("*.md"))) == 1
