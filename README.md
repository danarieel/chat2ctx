# chat2ctx

Convert ChatGPT, Claude, and Grok conversation exports to Markdown. Scan source files and generated output for common sensitive-data patterns before sharing them.

## Description

**chat2ctx** is a local Python CLI. It has no runtime dependencies outside the Python standard library and does not upload data to external services.

The scanner is heuristic, not a DLP product or a guarantee that a file is safe to publish. Always review findings and the files themselves.

## Stack

- Python 3.10+
- Standard library at runtime
- pytest and Ruff for development
- GitHub Actions for CI
- Docker

## Features

- Convert ChatGPT, Claude, and Grok exports into one Markdown file per conversation; create new output directories with restrictive permissions and generated files as owner-only on POSIX.
- Follow the selected ChatGPT conversation branch (current_node).
- Normalize known user and assistant roles; ignore service messages.
- Sort Grok responses by supported timestamps.
- Scan text for email addresses, phone numbers, Luhn-valid card numbers, selected crypto addresses, common API tokens, bearer tokens, JWTs, private-key headers, secret assignments, possible seed phrases, and custom keywords.
- Fully redact detected values in terminal and JSON output; only the detected value length is retained.
- Scan the selected root directory name, nested directory names (including empty directories), file names, and file contents; each directory or file name is checked once. Path-only findings use line 0 and a `path_` finding type.
- Skip common cache directories and symbolic links; report binary files as uninspected.
- Reject missing targets, invalid UTF-8 text, and files over the scan limit. Filesystem read errors reported by the operating system are surfaced as scan errors.

## Quick Start

Install the package:

~~~bash
python -m pip install -e .
~~~

Convert an export:

~~~bash
chat2ctx convert claude ./export/claude -o ./out/claude
chat2ctx convert chatgpt ./export/chatgpt -o ./out/chatgpt
chat2ctx convert grok ./export/grok -o ./out/grok
~~~

Scan generated Markdown:

~~~bash
chat2ctx scan ./out --keywords ./sample/keywords.txt
~~~

Scan the repository before publishing:

~~~bash
chat2ctx scan . --exclude tests --exclude sample --exclude .git
~~~

Exit codes:

- 0: no findings.
- 1: one or more findings.
- 2: invalid input or an I/O/parse error (argparse standard behavior).

Use --summary to print counts only or --json for machine-readable findings. These output modes are mutually exclusive. --exclude NAME can be repeated to skip files or directories with that exact name at any depth; it is not a glob or path filter. Keywords match whole words by default; --substring enables substring matching.

## Configuration

No environment variables or API credentials are required.

Custom keywords are loaded from a UTF-8 text file, one term per line. Blank lines and lines beginning with # are ignored. Terms are case-insensitive.

The scanner has a 10 MiB per-file limit. Export parsers have a separate 100 MiB per-file limit and reject JSON nested deeper than 1,000 containers. Oversized inputs cause a non-zero error instead of being silently treated as clean. Binary files containing NUL bytes in the initial block are reported as `binary_skipped` findings, and invalid UTF-8 text is rejected rather than partially scanned.

## Development

~~~bash
python -m pip install -e ".[dev]"
python -m compileall -q src tests
ruff check .
python -m pytest -q
python -m pip wheel --no-deps --wheel-dir dist .
~~~

`make check` runs compile, lint, tests, and the repository source scan. It does not build the wheel. CI tests Python 3.10, 3.12, and 3.13.

## Security and Privacy

- Do not commit real conversation exports, generated conversations, databases, archives, credentials, or private keys.
- The sample directory is reserved for synthetic fixtures only.
- .gitignore is a convenience, not a security boundary. Review staged files and Git history before publishing.
- The scanner uses regular expressions and heuristics. It can miss secrets, produce false positives, and does not inspect images, attachments, encrypted files, or compressed archives.
- GitHub Actions runs Gitleaks against the complete checked-out Git history; local scans do not replace this history check.
- A clean scan does not prove that a file contains no personal or confidential information.
- Findings are masked, but file names and custom keyword values should still be treated as potentially sensitive input.

## Supported Export Layouts

- ChatGPT: a JSON file (the filename is unrestricted) or a directory containing one or more `conversations*.json` files.
- Claude: `conversations.json`, its containing directory, or a direct JSON file.
- Grok: `prod-grok-backend.json`, a direct JSON file, or a directory containing that filename recursively. If multiple matches exist, the first path in sorted order is selected.

Export schemas are not stable public APIs. Unsupported schema changes should fail clearly and be covered by synthetic regression fixtures.

## License

MIT
