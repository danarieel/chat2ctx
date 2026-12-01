from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from chat2ctx import __version__
from chat2ctx.converters import PARSERS, write_markdown
from chat2ctx.scan import load_keywords, scan_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chat2ctx",
        description="Convert AI chat exports to Markdown and scan them for sensitive data.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    conv = sub.add_parser("convert", help="convert an export to one Markdown file per chat")
    conv.add_argument("source", choices=sorted(PARSERS), help="which service the export is from")
    conv.add_argument("input", type=Path, help="export folder or JSON file")
    conv.add_argument("-o", "--output", type=Path, required=True, help="output folder")

    scan = sub.add_parser("scan", help="look for sensitive data (best effort, masked output)")
    scan.add_argument("path", type=Path, help="file or folder to scan")
    scan.add_argument("--keywords", type=Path, help="text file, one keyword per line")
    scan.add_argument(
        "--exclude", action="append", default=[], metavar="NAME",
        help="folder or file name to skip (repeatable)",
    )
    scan.add_argument(
        "--substring", action="store_true",
        help="match keywords inside words (default: whole words only)",
    )
    scan.add_argument("--summary", action="store_true", help="print only counts per finding type")
    scan.add_argument("--json", action="store_true", help="machine-readable output")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "convert":
        written, skipped = write_markdown(PARSERS[args.source](args.input), args.output)
        print(f"{args.source}: written {written}, skipped empty {skipped}")
        return 0

    findings = scan_path(args.path, load_keywords(args.keywords), args.exclude, args.substring)
    if args.summary:
        for kind, count in Counter(f.kind for f in findings).most_common():
            print(f"{count:6d}  {kind}")
        print(f"{len(findings):6d}  total")
    elif args.json:
        print(json.dumps([asdict(f) for f in findings], ensure_ascii=False, indent=2))
    else:
        for f in findings:
            print(f"{f.path}:{f.line}  {f.kind}  {f.snippet}")
        print(f"findings: {len(findings)}", file=sys.stderr)
    return 1 if findings else 0
