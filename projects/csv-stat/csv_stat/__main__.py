from __future__ import annotations

import argparse
import sys
from typing import List, Optional, Sequence

from .core import analyze_csv, format_stats, stats_to_json


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="csv-stat",
        description=(
            "Print per-column statistics for CSV data. Reads a header row and "
            "reports count, empty count, and either numeric min/max/mean/median "
            "or shortest/longest values for each column."
        ),
        epilog=(
            "Examples:\n"
            "  csv-stat data.csv\n"
            "  csv-stat data.csv --columns name,age\n"
            "  cat data.csv | csv-stat - --json\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "file",
        metavar="FILE",
        help="Path to the CSV file, or '-' to read from stdin.",
    )
    parser.add_argument(
        "--columns",
        metavar="a,b",
        default=None,
        help="Comma-separated list of column names to report (default: all).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit statistics as JSON instead of human-readable text.",
    )
    return parser


def _parse_columns(raw: Optional[str]) -> Optional[List[str]]:
    if raw is None:
        return None
    columns = [part.strip() for part in raw.split(",")]
    if not columns or any(not c for c in columns):
        raise ValueError("--columns must be a non-empty comma-separated list of names")
    return columns


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        columns = _parse_columns(args.columns)
    except ValueError as exc:
        parser.error(str(exc))

    try:
        stats = analyze_csv(args.file, columns=columns)
    except FileNotFoundError:
        print(f"csv-stat: error: file not found: {args.file}", file=sys.stderr)
        return 1
    except IsADirectoryError:
        print(f"csv-stat: error: not a file: {args.file}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"csv-stat: error: cannot read {args.file}: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"csv-stat: error: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(stats_to_json(stats))
    else:
        output = format_stats(stats)
        if output:
            print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
