"""Command-line interface for cron-explain."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from typing import List, Optional

from .parser import CronError, describe, next_runs


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m cron_explain",
        description="Parse and explain five-field cron expressions.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    explain = sub.add_parser("explain", help="describe a cron expression")
    explain.add_argument("expression", help="five-field cron expression")

    nxt = sub.add_parser("next", help="show upcoming matching times")
    nxt.add_argument("expression", help="five-field cron expression")
    nxt.add_argument("--from", dest="start", default=None,
                     help="ISO timestamp to search from (default: now)")
    nxt.add_argument("--count", type=int, default=1,
                     help="number of matches to print")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "explain":
            print(describe(args.expression))
            return 0
        start = datetime.fromisoformat(args.start) if args.start else datetime.now()
        for moment in next_runs(args.expression, start, args.count):
            print(moment.isoformat(timespec="seconds"))
        return 0
    except (CronError, ValueError) as exc:
        print(f"cron-explain: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
