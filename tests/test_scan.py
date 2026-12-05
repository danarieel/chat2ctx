import json

import pytest

from chat2ctx.cli import main
from chat2ctx.scan import load_keywords, luhn_ok, mask, scan_path, scan_path_report, scan_text


def kinds(text, keywords=()):
    return {finding.kind for finding in scan_text(text, keywords)}


def test_email_is_masked():
    findings = scan_text("write to alice@example.com please")
    assert [finding.kind for finding in findings] == ["email"]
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
    assert "api_key" in kinds("github_pat_" + "A" * 30)
    assert "bearer_token" in kinds("Authorization: Bearer " + "A" * 24)


def test_seed_phrase_heuristic_avoids_prose_and_code():
    phrase = (
        "abandon ability able about above absent "
        "absorb abstract absurd accident account accuse"
    )
    assert "possible_seed_phrase" in kinds(phrase)
    punctuated = "abandon, ability, able, about, above, absent, "
    punctuated += "absorb, abstract, absurd, accident, account, accuse"
    assert "possible_seed_phrase" in kinds(punctuated)
    assert "possible_seed_phrase" not in kinds("just a short sentence")
    assert "possible_seed_phrase" not in kinds(
        "Convert ChatGPT, Claude, and Grok exports into one Markdown file per conversation."
    )
    assert "possible_seed_phrase" not in kinds(
        "def _free(taken: list[tuple[int, int]], span: tuple[int, int]) -> bool:"
    )


def test_secret_assignment():
    assert "secret_assignment" in kinds("password: hunter2hunter2")


def test_keywords_are_masked_and_whole_word_by_default():
    findings = scan_text("my diagnosis was fine", keywords=["diagnosis"])
    assert findings[0].kind == "keyword"
    assert "diagnosis" not in findings[0].snippet
    assert "keyword" not in kinds("a debtor appeared", keywords=["debt"])
    assert "keyword" in {
        finding.kind for finding in scan_text("a debtor appeared", ["debt"], substring=True)
    }
    assert "keyword" in kinds("долг растёт", keywords=["долг"])
    assert "keyword" not in kinds("долгосрочно", keywords=["долг"])


def test_load_keywords_deduplicates_and_ignores_comments(tmp_path):
    source = tmp_path / "keywords.txt"
    source.write_text("# comment\nDiagnosis\ndiagnosis\n\n", encoding="utf-8")
    assert load_keywords(source) == ["diagnosis"]


def test_scan_path_skips_git_binary_build_and_symlinks(tmp_path):
    (tmp_path / "a.md").write_text("mail bob@example.org", encoding="utf-8")
    for directory in (".git", "build", "dist", "chat2ctx.egg-info"):
        (tmp_path / directory).mkdir()
        (tmp_path / directory / "x.txt").write_text("mail eve@example.org", encoding="utf-8")
    (tmp_path / "bin.dat").write_bytes(b"\0\0 bob@example.org")
    external = tmp_path.parent / "external-secret.txt"
    external.write_text("mail symlink@example.org", encoding="utf-8")
    try:
        (tmp_path / "link.txt").symlink_to(external)
    except OSError:
        pass

    found = scan_path(tmp_path)
    assert {finding.kind for finding in found} == {"email", "binary_skipped"}
    assert {finding.path for finding in found} == {"a.md", "bin.dat"}
    external.unlink()


def test_scan_path_exclude_and_single_file(tmp_path):
    (tmp_path / "tests").mkdir()
    fake = tmp_path / "tests" / "fake.md"
    fake.write_text("bob@example.org", encoding="utf-8")
    assert len(scan_path(tmp_path)) == 1
    assert scan_path(tmp_path, exclude=("tests",)) == []
    assert scan_path(fake, exclude=("fake.md",)) == []


def test_scan_path_masks_pii_and_custom_keywords_in_filename(tmp_path):
    secret_file = tmp_path / "diagnosis_alice@example.org.txt"
    secret_file.write_text("bob@example.net diagnosis", encoding="utf-8")
    finding = scan_path(secret_file, keywords=["diagnosis"])[0]
    assert "diagnosis" not in finding.path.casefold()
    assert "alice@example.org" not in finding.path
    assert "bob@example.net" not in finding.snippet


def test_scan_path_detects_sensitive_data_in_filename(tmp_path):
    source = tmp_path / "alice@example.org.txt"
    source.write_text("ordinary content", encoding="utf-8")

    findings = scan_path(source)

    assert [(finding.kind, finding.line) for finding in findings] == [("path_email", 0)]
    assert "\n" not in findings[0].path
    assert "alice@example.org" not in findings[0].snippet


def test_scan_path_detects_custom_keywords_in_nested_directory_names(tmp_path):
    nested = tmp_path / "private-client-reference-928374"
    nested.mkdir()
    source = nested / "clean.txt"
    source.write_text("ordinary content", encoding="utf-8")

    findings = scan_path(tmp_path, keywords=["private-client-reference-928374"])

    assert len(findings) == 1
    assert findings[0].kind == "path_keyword"
    assert findings[0].line == 0
    assert "private-client-reference-928374" not in findings[0].path
    assert "private-client-reference-928374" not in findings[0].snippet


def test_scan_path_missing_file_fails_closed(tmp_path):
    with pytest.raises(FileNotFoundError):
        scan_path(tmp_path / "missing.txt")


def test_scan_path_streams_files_larger_than_previous_limit(tmp_path):
    source = tmp_path / "large.txt"
    padding = "🙂" * (3 * 1024 * 1024)
    with source.open("w", encoding="utf-8") as stream:
        stream.write(padding)
        stream.write("\nalice@example.org\n")

    findings = scan_path(source)

    assert [(finding.kind, finding.line) for finding in findings] == [("email", 2)]

def test_cli_exit_codes_and_summary(tmp_path, capsys):
    clean = tmp_path / "clean.md"
    clean.write_text("nothing here", encoding="utf-8")
    assert main(["scan", str(clean)]) == 0
    capsys.readouterr()

    dirty = tmp_path / "dirty.md"
    dirty.write_text("bob@example.org", encoding="utf-8")
    assert main(["scan", str(dirty), "--summary"]) == 1
    output = capsys.readouterr().out
    assert "email" in output
    assert "total" in output


def test_cli_json_output_is_masked(tmp_path, capsys):
    source = tmp_path / "diagnosis.txt"
    source.write_text("diagnosis alice@example.org", encoding="utf-8")
    keywords = tmp_path / "keywords.txt"
    keywords.write_text("diagnosis\n", encoding="utf-8")

    assert main(["scan", str(source), "--keywords", str(keywords), "--json"]) == 1
    output = capsys.readouterr().out
    findings = json.loads(output)
    assert len(findings) == 3
    assert [finding["kind"] for finding in findings] == [
        "path_keyword",
        "email",
        "keyword",
    ]
    assert "diagnosis" not in output
    assert "alice@example.org" not in output


def test_cli_rejects_missing_paths_and_conflicting_modes(tmp_path):
    with pytest.raises(SystemExit) as missing:
        main(["scan", str(tmp_path / "missing.txt")])
    assert missing.value.code == 2

    source = tmp_path / "clean.txt"
    source.write_text("clean", encoding="utf-8")
    with pytest.raises(SystemExit) as conflict:
        main(["scan", str(source), "--summary", "--json"])
    assert conflict.value.code == 2


def test_scan_path_skips_excluded_root_directory(tmp_path):
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "config").write_text("mail alice@example.org", encoding="utf-8")
    assert scan_path(git_dir) == []

    build_dir = tmp_path / "build"
    build_dir.mkdir()
    (build_dir / "artifact.txt").write_text("mail bob@example.org", encoding="utf-8")
    assert scan_path(build_dir) == []


def test_scanner_tolerates_deterministic_unicode_and_control_text():
    import random

    rng = random.Random(20261205)
    alphabet = (
        "abcXYZ0123456789 @.+-_:/" + "\t\n"
        + "диагноз東京🙂" + "\u200b\u202e\x00"
    )
    for _ in range(500):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 512)))
        findings = scan_text(text, keywords=["diagnosis", "диагноз"])
        assert all(finding.line >= 1 for finding in findings)
        assert all(finding.snippet for finding in findings)


def test_scanner_never_echoes_custom_keywords_in_findings():
    secret_term = "private-client-reference-928374"
    findings = scan_text(
        f"case {secret_term} and alice@example.org",
        keywords=[secret_term],
    )
    assert len(findings) == 2
    assert all(secret_term not in finding.snippet for finding in findings)
    assert all("alice@example.org" not in finding.snippet for finding in findings)


def test_scan_path_rejects_invalid_utf8(tmp_path):
    source = tmp_path / "invalid.txt"
    source.write_bytes(b"alice@example.org\xff")

    with pytest.raises(ValueError, match="not valid UTF-8"):
        scan_path(source)


def test_scan_path_reports_binary_files_as_uninspected(tmp_path):
    source = tmp_path / "image.bin"
    source.write_bytes(b"\x89PNG\x00binary payload")
    findings = scan_path(source)

    assert len(findings) == 1
    assert findings[0].kind == "binary_skipped"
    assert findings[0].path == "image.bin"


def test_mask_never_discloses_prefix_or_suffix():
    value = "alice@example.com"
    redacted = mask(value)

    assert redacted == f"[REDACTED; len={len(value)}]"
    assert "alice" not in redacted
    assert "com" not in redacted


def test_scanner_detects_jwt_private_key_and_google_api_key_patterns():
    assert "jwt" in kinds(
        "token eyJabcdefghijk.abcdefghijk.abcdefghijk"
    )
    assert "private_key_header" in kinds(
        "-----BEGIN OPENSSH PRIVATE KEY-----"
    )
    assert "api_key" in kinds("AIza" + "A" * 35)
    assert "api_key" in kinds("gho_" + "A" * 36)
    assert "api_key" in kinds("ya29." + "A" * 24)
    assert "api_key" in kinds("ASIA" + "A" * 16)
    assert "api_key" in kinds("rk_live_" + "A" * 24)


def test_scan_path_redacts_personal_data_from_missing_path_errors(tmp_path):
    missing = tmp_path / "alice@example.org" / "missing.txt"
    with pytest.raises(FileNotFoundError) as error:
        scan_path(missing)
    assert "alice@example.org" not in str(error.value)

def test_scan_path_detects_sensitive_root_directory_name(tmp_path):
    root = tmp_path / "alice@example.org"
    root.mkdir()

    findings = scan_path(root)

    assert [(finding.kind, finding.line) for finding in findings] == [("path_email", 0)]
    assert "alice@example.org" not in findings[0].path
    assert "alice@example.org" not in findings[0].snippet


def test_scan_path_detects_sensitive_empty_directory_name(tmp_path):
    root = tmp_path / "exports"
    nested = root / "private-client-reference-928374"
    nested.mkdir(parents=True)

    findings = scan_path(root, keywords=["private-client-reference-928374"])

    assert len(findings) == 1
    assert findings[0].kind == "path_keyword"
    assert findings[0].line == 0
    assert "private-client-reference-928374" not in findings[0].path


def test_scan_path_does_not_duplicate_directory_name_findings(tmp_path):
    root = tmp_path / "exports"
    nested = root / "alice@example.org"
    nested.mkdir(parents=True)
    (nested / "one.txt").write_text("clean", encoding="utf-8")
    (nested / "two.txt").write_text("also clean", encoding="utf-8")

    findings = scan_path(root)

    assert [(finding.kind, finding.path) for finding in findings] == [
        ("path_email", "[REDACTED; len=17]")
    ]

def test_scan_path_exclude_applies_to_root_directory(tmp_path):
    root = tmp_path / "excluded-root"
    root.mkdir()

    assert scan_path(
        root,
        keywords=["excluded-root"],
        exclude=("excluded-root",),
    ) == []

def test_scan_path_sanitizes_control_characters_in_displayed_paths(tmp_path):
    source = tmp_path / "alice@example.org\nforged.txt"
    source.write_text("ordinary content", encoding="utf-8")

    findings = scan_path(source)

    assert len(findings) == 1
    assert findings[0].kind == "path_email"
    assert "\\n" not in findings[0].path
    assert "alice@example.org" not in findings[0].path


def test_scan_path_fails_closed_when_nested_directory_cannot_be_read(tmp_path, monkeypatch):
    import chat2ctx.scan as scanner

    restricted = tmp_path / "alice@example.org"
    restricted.mkdir()
    original_scandir = scanner.os.scandir

    def guarded_scandir(path):
        if str(path) == str(restricted):
            raise PermissionError("permission denied", str(path))
        return original_scandir(path)

    monkeypatch.setattr(scanner.os, "scandir", guarded_scandir)

    with pytest.raises(ValueError, match="unable to scan path") as error:
        scan_path(tmp_path)

    assert "alice@example.org" not in str(error.value)


def test_load_keywords_rejects_oversized_file(tmp_path, monkeypatch):
    import chat2ctx.scan as scanner

    source = tmp_path / "keywords.txt"
    source.write_text("private", encoding="utf-8")
    monkeypatch.setattr(scanner, "MAX_KEYWORD_BYTES", 3)

    with pytest.raises(ValueError, match="keyword file exceeds"):
        load_keywords(source)


def test_load_keywords_rejects_invalid_utf8(tmp_path):
    source = tmp_path / "keywords.txt"
    source.write_bytes(b"private\xff")

    with pytest.raises(ValueError, match="not valid UTF-8"):
        load_keywords(source)


def test_scan_path_masks_possible_seed_phrase_in_directory_name(tmp_path):
    phrase = (
        "abandon ability able about above absent absorb abstract absurd accident account accuse"
    )
    source = tmp_path / phrase
    source.mkdir()

    findings = scan_path(source)

    assert len(findings) == 1
    assert findings[0].kind == "path_possible_seed_phrase"
    assert phrase not in findings[0].path
    assert phrase not in findings[0].snippet


def test_scan_path_uses_deterministic_directory_order(tmp_path):
    (tmp_path / "zeta").mkdir()
    (tmp_path / "alpha").mkdir()
    (tmp_path / "zeta" / "z.txt").write_text("alice@example.org", encoding="utf-8")
    (tmp_path / "alpha" / "a.txt").write_text("bob@example.org", encoding="utf-8")

    findings = scan_path(tmp_path)

    assert [finding.path for finding in findings if finding.kind == "email"] == [
        "alpha/a.txt",
        "zeta/z.txt",
    ]


def test_scan_path_rejects_symlink_ancestor(tmp_path):
    target = tmp_path / "outside"
    target.mkdir()
    source = target / "clean.txt"
    source.write_text("ordinary content", encoding="utf-8")
    link = tmp_path / "parent-link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks are unavailable on this platform")

    with pytest.raises(ValueError, match="symbolic link"):
        scan_path(link / "clean.txt")


def test_scan_path_masks_recovery_phrase_in_filename_component(tmp_path):
    phrase = (
        "abandon ability able about above absent absorb abstract absurd accident account accuse"
    )
    nested = tmp_path / "exports"
    nested.mkdir()
    source = nested / f"{phrase}.txt"
    source.write_text("ordinary content", encoding="utf-8")

    findings = scan_path(nested)

    assert len(findings) == 1
    assert findings[0].kind == "path_possible_seed_phrase"
    assert phrase not in findings[0].path


def test_scan_path_report_continues_after_file_read_error(tmp_path, monkeypatch):
    blocked = tmp_path / "blocked.txt"
    blocked.write_text("hidden@example.org", encoding="utf-8")
    readable = tmp_path / "readable.txt"
    readable.write_text("visible@example.org", encoding="utf-8")
    original_open = type(blocked).open

    def guarded_open(path, *args, **kwargs):
        if path == blocked:
            raise PermissionError("permission denied", str(path))
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(type(blocked), "open", guarded_open)
    report = scan_path_report(tmp_path)

    assert report.unscanned_files == ["blocked.txt (I/O error)"]
    assert [finding.kind for finding in report.findings] == ["email"]
    assert report.findings[0].path == "readable.txt"


def test_cli_returns_two_and_warns_when_scan_is_incomplete(tmp_path, monkeypatch, capsys):
    blocked = tmp_path / "blocked.txt"
    blocked.write_text("hidden@example.org", encoding="utf-8")
    readable = tmp_path / "readable.txt"
    readable.write_text("visible@example.org", encoding="utf-8")
    original_open = type(blocked).open

    def guarded_open(path, *args, **kwargs):
        if path == blocked:
            raise PermissionError("permission denied", str(path))
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(type(blocked), "open", guarded_open)
    result = main(["scan", str(tmp_path), "--json"])
    captured = capsys.readouterr()

    assert result == 2
    assert "unscanned paths" in captured.err
    payload = json.loads(captured.out)
    assert [item["kind"] for item in payload] == ["email"]


def test_cli_missing_keywords_file_is_clean_error(tmp_path, capsys):
    source = tmp_path / "clean.txt"
    source.write_text("ordinary text", encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        main(["scan", str(source), "--keywords", str(tmp_path / "missing-keywords.txt")])

    captured = capsys.readouterr()
    assert error.value.code == 2
    assert "missing-keywords.txt" in captured.err
    assert "Traceback" not in captured.err


def test_cli_missing_scan_path_is_exit_two_without_findings_summary(tmp_path, capsys):
    with pytest.raises(SystemExit) as error:
        main(["scan", str(tmp_path / "missing.txt")])

    captured = capsys.readouterr()
    assert error.value.code == 2
    assert "does not exist" in captured.err
    assert "findings: 0" not in captured.err
    assert "Traceback" not in captured.err


def test_unreadable_file_mode_is_reported_when_not_running_as_root(tmp_path, capsys):
    import os

    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("chmod 000 is not restrictive for root")
    source = tmp_path / "unreadable.txt"
    source.write_text("ordinary text", encoding="utf-8")
    source.chmod(0)

    result = main(["scan", str(source)])

    captured = capsys.readouterr()
    assert result == 2
    assert "unscanned paths" in captured.err


def test_secret_assignment_patterns_mask_only_the_value():
    cases = [
        "GITHUB_TOKEN=synthetic_github_value_12345",
        'client_secret="synthetic client secret value"',
        "API_KEY=/synthetic/api/key/value",
        "api_key='synthetic quoted api key'",
        "apikey=synthetic_apikey_value",
        '"password": "synthetic-json-password"',
        "password='synthetic single quoted password'",
    ]

    for source in cases:
        findings = [item for item in scan_text(source) if item.kind == "secret_assignment"]
        assert len(findings) == 1, source
        assert findings[0].snippet.startswith(source.split("=")[0].split(":")[0].strip('"') + " ")
        for value in (
            "synthetic_github_value_12345",
            "synthetic client secret value",
            "/synthetic/api/key/value",
            "synthetic quoted api key",
            "synthetic_apikey_value",
            "synthetic-json-password",
            "synthetic single quoted password",
        ):
            assert value not in findings[0].snippet


def test_secret_assignment_avoids_obvious_prose_and_substrings():
    prose = [
        "the secretary called this morning",
        "the tokenizer split the sentence",
        "the token is stored elsewhere",
        "the secret is not known",
        "this passwordless flow is convenient",
        "a client_secretary spoke",
    ]
    for source in prose:
        assert "secret_assignment" not in kinds(source), source


def test_pem_header_and_jwt_detection_cover_requested_shapes():
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.signature_123"
    findings = scan_text(
        "jwt=" + jwt + "\n-----BEGIN ENCRYPTED PRIVATE KEY-----"
    )
    assert "jwt" in {finding.kind for finding in findings}
    assert "private_key_header" in {finding.kind for finding in findings}
    assert all(jwt not in finding.snippet for finding in findings)


def test_sample_directory_contains_only_reviewed_fixtures():
    from pathlib import Path

    sample = Path(__file__).resolve().parents[1] / "sample"
    actual = sorted(
        path.relative_to(sample).as_posix()
        for path in sample.rglob("*")
        if path.is_file()
    )
    assert actual == [
        "chatgpt/conversations-000.json",
        "claude/conversations.json",
        "grok/a/b/prod-grok-backend.json",
        "keywords.txt",
    ]
    assert scan_path(sample) == []


def test_cli_reports_binary_skip_count_only_on_stderr(tmp_path, capsys):
    source = tmp_path / "binary.dat"
    source.write_bytes(b"\x89PNG\x00synthetic binary")
    result = main(["scan", str(source), "--json"])
    captured = capsys.readouterr()

    assert result == 0
    assert "skipped 1 binary file" in captured.err
    payload = json.loads(captured.out)
    assert [item["kind"] for item in payload] == ["binary_skipped"]
