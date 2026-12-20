"""Command-line interface for jsonl-query."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Optional, Sequence

from .core import MalformedJSON, Query, parse_select, parse_where, query


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jsonl-query",
        description="Filter and project JSON Lines records.",
        epilog=(
            "Examples:\n"
            "  jsonl-query data.jsonl --where user.age '>=' 18\n"
            "  jsonl-query data.jsonl --select user.name,user.age\n"
            "  jsonl-query data.jsonl --where name contains al --select name"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "file",
        metavar="FILE",
        help="path to a JSON Lines file ('-' for stdin)",
    )
    parser.add_argument(
        "--where",
        nargs=3,
        metavar=("PATH", "OP", "VALUE"),
        help="filter records by PATH OP VALUE; OP is one of ==, !=, >, >=, <, <=, contains",
    )
    parser.add_argument(
        "--select",
        metavar="PATH1,PATH2",
        help="comma-separated dot-separated paths to include in output",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    where = None
    if args.where is not None:
        path, op, value = args.where
        try:
            where = parse_where(path, op, value)
        except ValueError as exc:
            parser.error(str(exc))

    select = parse_select(args.select) if args.select else ()
    spec = Query(where=where, select=select)

    try:
        if args.file == "-":
            lines = sys.stdin
            close = False
        else:
            lines = open(args.file, "r", encoding="utf-8")
            close = True
        try:
            for result in query(lines, spec):
                print(json.dumps(result, ensure_ascii=False))
        finally:
            if close:
                lines.close()
    except MalformedJSON as exc:
        print(f"jsonl-query: malformed JSON: {exc}", file=sys.stderr)
        return 1
    except (OSError, UnicodeDecodeError) as exc:
        print(f"jsonl-query: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
