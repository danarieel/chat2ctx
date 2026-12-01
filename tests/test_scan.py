from chat2ctx.cli import main
from chat2ctx.scan import luhn_ok, scan_path, scan_text


def kinds(text, keywords=()):
    return {f.kind for f in scan_text(text, keywords)}


def test_email_is_masked():
    findings = scan_text("write to alice@example.com please")
    assert [f.kind for f in findings] == ["email"]
    assert "alice@example.com" not in findings[0].snippet


def test_card_needs_valid_luhn():
    assert luhn_ok("4111111111111111")
    assert "card_number" in kinds("card 4111 1111 1111 1111")
    assert "card_number" not in kinds("order 1234 5678 9012 3456")


def test_phone_formats():
    assert "phone" in kinds("call +7 912 345-67-89")
    assert "phone" in kinds("call 8 (912) 345-67-89")
    assert "phone" not in kinds("date 2026-01-02")


def test_crypto_addresses_and_keys():
    assert "eth_address" in kinds("0x" + "ab" * 20)
    assert "btc_address" in kinds("bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq")
    assert "api_key" in kinds("key sk-A1b2C3d4E5f6G7h8I9j0K1")


def test_seed_phrase_heuristic():
    phrase = (
        "abandon ability able about above absent "
        "absorb abstract absurd accident account accuse"
    )
    assert "possible_seed_phrase" in kinds(phrase)
    assert "possible_seed_phrase" not in kinds("just a short sentence")


def test_secret_assignment():
    assert "secret_assignment" in kinds("password: hunter2hunter2")


def test_keywords():
    assert "keyword" in kinds("my diagnosis was fine", keywords=["diagnosis"])


def test_scan_path_skips_git_and_binary(tmp_path):
    (tmp_path / "a.md").write_text("mail bob@example.org", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "x.txt").write_text("mail eve@example.org", encoding="utf-8")
    (tmp_path / "bin.dat").write_bytes(b"\0\0 bob@example.org")
    found = scan_path(tmp_path)
    assert len(found) == 1
    assert found[0].path.endswith("a.md")


def test_cli_exit_code(tmp_path):
    clean = tmp_path / "clean.md"
    clean.write_text("nothing here", encoding="utf-8")
    assert main(["scan", str(clean)]) == 0
    dirty = tmp_path / "dirty.md"
    dirty.write_text("bob@example.org", encoding="utf-8")
    assert main(["scan", str(dirty)]) == 1


def test_scan_path_exclude(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "fake.md").write_text("bob@example.org", encoding="utf-8")
    assert len(scan_path(tmp_path)) == 1
    assert scan_path(tmp_path, exclude=("tests",)) == []
    assert main(["scan", str(tmp_path), "--exclude", "tests"]) == 0


def test_keywords_match_whole_words_by_default():
    assert "keyword" in kinds("my debt is big", keywords=["debt"])
    assert "keyword" not in kinds("a debtor appeared", keywords=["debt"])
    assert "keyword" in {f.kind for f in scan_text("a debtor appeared", ["debt"], substring=True)}
    assert "keyword" in kinds("долг растёт", keywords=["долг"])
    assert "keyword" not in kinds("долгосрочно", keywords=["долг"])


def test_cli_summary(tmp_path, capsys):
    f = tmp_path / "x.md"
    f.write_text("a@example.org\nb@example.org\n", encoding="utf-8")
    assert main(["scan", str(f), "--summary"]) == 1
    out = capsys.readouterr().out
    assert "2  email" in out and "2  total" in out
