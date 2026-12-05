# chat2ctx

A local Python CLI for converting ChatGPT, Claude, and Grok conversation exports into Markdown, then scanning files and paths for common sensitive-data patterns.

## Description

**chat2ctx** is an installable command-line package with no runtime dependencies outside the Python standard library. Conversion and scanning run locally; conversation exports are not uploaded to external services.

The project focuses on text-based exports and best-effort detection. It is not a DLP product, malware scanner, or guarantee that a file is safe to share.

## Features

- Convert ChatGPT, Claude, and Grok exports into one Markdown file per conversation.
- Follow the selected ChatGPT conversation branch using `current_node`.
- Preserve message order and duplicate messages; normalize known user and assistant roles.
- Sort Grok responses by supported timestamps.
- Scan file contents, file names, directory names, and the selected root directory name.
- Detect common email, phone, payment-card, selected crypto-address, API-token, Bearer-token, JWT, private-key-header, secret-assignment, and possible recovery-phrase patterns.
- Scan for custom keywords supplied in a UTF-8 text file.
- Fully mask detected values in findings. Snippets contain a redaction marker and value length, not surrounding source text.
- Skip symbolic links and common cache/build directories; report binary files as uninspected.
- Bound export parsing and keyword-file sizes; scan text files incrementally without a fixed file-size cap.
- Avoid overwriting existing Markdown output files and use restrictive POSIX permissions.

## Installation

Requires Python 3.10 or newer.

Install from the repository:

```bash
git clone https://github.com/danarieel/chat2ctx.git
cd chat2ctx
python -m pip install .
```

Install development dependencies:

```bash
python -m pip install -e ".[dev]"
```

The package has no runtime third-party dependencies. Development tools are optional.

## Quick Start

Convert an export:

```bash
chat2ctx convert claude ./export/claude --output ./out/claude
chat2ctx convert chatgpt ./export/chatgpt --output ./out/chatgpt
chat2ctx convert grok ./export/grok --output ./out/grok
```

Scan the generated files:

```bash
chat2ctx scan ./out --keywords ./sample/keywords.txt
```

Scan a project before sharing it:

```bash
chat2ctx scan ./project --exclude .git --exclude .venv --exclude node_modules
```

Inspect available commands:

```bash
chat2ctx --help
chat2ctx convert --help
chat2ctx scan --help
chat2ctx --version
```

## CLI Reference

### Convert

```text
chat2ctx convert {chatgpt,claude,grok} INPUT --output OUTPUT
```

- `INPUT` is a supported JSON export file or source directory.
- `-o, --output` is required and names the output directory.
- Each non-empty conversation becomes one Markdown file.
- Existing files are never overwritten. Name collisions receive a numeric suffix.
- Output directories are created with mode `0700` and files with mode `0600` on POSIX systems.
- Conversion writes files to the requested directory. It does not read from stdin or write converted conversations to stdout.

### Scan

```text
chat2ctx scan PATH [--keywords FILE] [--exclude NAME ...]
                  [--substring] [--summary | --json]
```

| Option | Description |
|---|---|
| `PATH` | File or directory to scan |
| `--keywords FILE` | UTF-8 file containing one custom keyword per line |
| `--exclude NAME` | Skip a file or directory with this exact name; repeatable |
| `--substring` | Match keywords inside words; whole-word matching is the default |
| `--summary` | Print counts per finding type |
| `--json` | Print findings as JSON |

`--summary` and `--json` are mutually exclusive. `--exclude` matches an exact file or directory name at any depth; it is not a glob or relative-path filter. Blank keyword lines and lines beginning with `#` are ignored. Matching is case-insensitive.

By default, findings are written to stdout and the total finding count is written to stderr. JSON and summary modes write their result to stdout.

### Exit Codes

| Code | Meaning |
|---|---|
| `0` | Scan completed without findings (binary files containing NUL bytes are reported as skipped); conversion completed successfully |
| `1` | Scan completed and one or more sensitive-data findings were detected |
| `2` | Invalid arguments, an error, or an incomplete scan (for example, an unreadable file) |

## Supported Formats

### ChatGPT

- Accepts a direct JSON file with any filename.
- Accepts a directory containing one or more top-level files matching `conversations*.json`. Discovery is not recursive.
- Expects a JSON array of conversation objects with a `mapping` object.
- Follows only the branch referenced by `current_node`; sibling branches are not exported.
- Reads text entries from `message.content.parts`.
- Unsupported non-text parts and broken branch references produce an error instead of silently dropping content.

### Claude

- Accepts a direct JSON file or a directory containing `conversations.json`.
- Expects a JSON array with `chat_messages` arrays.
- Reads message `text` and text content blocks.
- Service roles are ignored. `thinking` blocks are intentionally excluded; unsupported content blocks produce an error.

### Grok

- Accepts a direct JSON file or a directory searched recursively for `prod-grok-backend.json`.
- Expects a JSON object with a `conversations` array. Each conversation record contains a `responses` array.
- Sorts responses by supported numeric, ISO, and Mongo-style timestamps.
- Unknown roles are ignored; malformed response records and non-text messages produce an error.
- If multiple matching files are found, the first path in sorted order is selected.

Unknown fields are ignored to allow forward-compatible additions. Required structures with invalid types are rejected. Empty conversations are skipped. Invalid or missing dates use the explicit `0000-00-00` sentinel. Duplicate messages are preserved. Export schemas are not stable public APIs; use synthetic fixtures to verify compatibility when providers change their formats.

## Examples

### Conversion

```bash
chat2ctx convert claude ./export/claude -o ./out/claude
```

A successful run reports the number of files written and empty conversations skipped. Generated files contain a Markdown title, normalized date, and ordered user/assistant messages.

### Redaction

The following values are synthetic examples, not real credentials or personal data.

Before scanning:

```text
Contact: alice [at] example [dot] test
Password (synthetic): hunter2hunter2
```

Masked findings:

```text
[REDACTED; len=14]
```

The scanner does not include surrounding source lines in snippets. A path-only finding uses line number `0` and a `path_` finding type. The original file is not modified; scanning only reports findings.

## Security Model

- All parsing, conversion, and scanning happen locally. No network calls are made by the application.
- Export files are limited to 100 MiB each. JSON nesting deeper than 1,000 containers is rejected.
- Text files are scanned incrementally without a fixed file-size limit. Files containing a NUL byte in the first 4 KiB are classified as `binary_skipped` and counted in a stderr warning.
- Custom keyword files are limited to 1 MiB and must be valid UTF-8.
- Invalid UTF-8 scan input is rejected rather than partially scanned.
- Directory traversal is deterministic and does not intentionally follow symbolic links. Unreadable files and traversal errors are reported as unscanned; the CLI exits with code `2`.
- Findings mask the complete detected match. The displayed replacement includes only the match length.
- Markdown output is created exclusively, so an existing file is not overwritten.
- GitHub Actions scans the complete Git history with Gitleaks.

The scanner uses regular expressions, checksums, and heuristics. It does not validate whether detected tokens are active, and it cannot establish whether a detected value is genuinely sensitive.

## Limitations

- Detection is best-effort. False positives and false negatives are expected; a clean scan is not proof that data is safe to publish.
- Pattern coverage is limited to the implemented formats and token families. Custom keywords can supplement, but not replace, review.
- Recovery-phrase detection is heuristic and does not validate a wallet word list or checksum.
- The scanner does not inspect images, audio, video, attachments, encrypted files, compressed archives, or binary formats.
- Binary files are reported as uninspected, not clean.
- ChatGPT sibling branches are not included. Non-text message payloads are not converted.
- Claude internal thinking blocks are omitted. Other unsupported non-text content is rejected.
- Grok projects, tasks, and media-post collections outside the supported conversation response structure are not converted.
- Stdin/stdout streaming, incremental conversion, and parallel scanning are not supported.
- File-system permissions and symlink checks reduce risk but do not eliminate every time-of-check/time-of-use race.
- File names and custom keywords may themselves contain sensitive information. Review paths and configuration files before sharing reports.

Do not commit real conversation exports, generated conversations, databases, archives, credentials, or private keys. The `sample/` directory contains synthetic fixtures only. `.gitignore` is a convenience, not a security boundary; review staged files and Git history before publishing.

## Docker Usage

Build the image locally:

```bash
docker build -t chat2ctx:0.1.0 .
```

The image runs as a non-root user (UID 10001) and has no runtime OS package dependencies.

Convert an export using read-only input and a writable output mount:

```bash
mkdir -p ./out
docker run --rm \
  --user "$(id -u):$(id -g)" \
  -v "$PWD/export/claude:/input:ro" \
  -v "$PWD/out:/output" \
  chat2ctx:0.1.0 convert claude /input --output /output
```

Scan a mounted directory:

```bash
docker run --rm --read-only --tmpfs /tmp \
  -v "$PWD/export:/data:ro" \
  chat2ctx:0.1.0 scan /data --json
```

The container filesystem can be read-only for scanning and CLI inspection. Conversion requires a writable output mount. When using the image's default UID, ensure the mounted output directory is writable by UID 10001; alternatively, run with your host UID as shown above.

## Development

Create an isolated environment and install development tools:

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
```

Run the standard checks:

```bash
make check
```

Individual commands:

```bash
python -m compileall -q src tests
ruff check .
python -m pytest -q
pip-audit .
chat2ctx scan . --exclude tests --exclude .git --exclude README.md
```

## Testing

The test suite uses synthetic data only. It covers supported export layouts, malformed and oversized JSON, nesting limits, Unicode content and paths, duplicate messages, unsupported content, output collisions, symlink handling, permissions, scanner detection and masking, invalid encodings, directory traversal errors, CLI exit codes, and stdout/stderr behavior.

CI tests Python 3.10, 3.11, 3.12, and 3.13. It runs compilation, Ruff, pytest, dependency consistency and vulnerability audits, builds a wheel, installs and invokes the wheel outside the source tree, and scans tracked source files including the synthetic `sample/` fixtures. A separate Docker job verifies the entrypoint on a read-only filesystem, non-root execution, and conversion through an explicit writable mount.

## License

MIT. See [LICENSE](LICENSE).
