from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from chat2ctx import __version__
from chat2ctx.converters import PARSERS, write_markdown
from chat2ctx.scan import load_keywords, scan_path_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chat2ctx",
        description="Convert AI chat exports to Markdown and scan them for sensitive data.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    convert = subparsers.add_parser(
        "convert", help="convert an export to one Markdown file per chat"
    )
    convert.add_argument("source", choices=sorted(PARSERS), help="which service the export is from")
    convert.add_argument("input", type=Path, help="export folder or JSON file")
    convert.add_argument("-o", "--output", type=Path, required=True, help="output folder")

    scan = subparsers.add_parser(
        "scan", help="look for sensitive data (best effort, masked output)"
    )
    scan.add_argument("path", type=Path, help="file or folder to scan")
    scan.add_argument("--keywords", type=Path, help="text file, one keyword per line")
    scan.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="NAME",
        help="folder or file name to skip (repeatable)",
    )
    scan.add_argument(
        "--substring",
        action="store_true",
        help="match keywords inside words (default: whole words only)",
    )
    output = scan.add_mutually_exclusive_group()
    output.add_argument("--summary", action="store_true", help="print counts per finding type")
    output.add_argument("--json", action="store_true", help="machine-readable output")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "convert":
            written, skipped = write_markdown(PARSERS[args.source](args.input), args.output)
            print(f"{args.source}: written {written}, skipped empty {skipped}")
            return 0

        keywords = load_keywords(args.keywords)
        report = scan_path_report(args.path, keywords, args.exclude, args.substring)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    findings = report.findings
    if report.unscanned_files:
        print(
            "warning: scan incomplete; unscanned paths: "
            + ", ".join(report.unscanned_files),
            file=sys.stderr,
        )
    if report.binary_files:
        print(
            f"warning: skipped {report.binary_files} binary file(s) containing NUL bytes",
            file=sys.stderr,
        )

    if args.summary:
        for kind, count in Counter(finding.kind for finding in findings).most_common():
            print(f"{count:6d}  {kind}")
        print(f"{len(findings):6d}  total")
    elif args.json:
        print(json.dumps([asdict(finding) for finding in findings], ensure_ascii=False, indent=2))
    else:
        for finding in findings:
            print(f"{finding.path}:{finding.line}  {finding.kind}  {finding.snippet}")
        print(f"findings: {len(findings)}", file=sys.stderr)

    if report.unscanned_files:
        return 2
    return 1 if any(finding.kind != "binary_skipped" for finding in findings) else 0
