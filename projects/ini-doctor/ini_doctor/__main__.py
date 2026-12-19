"""Command-line interface for INI Doctor."""

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from .core import Problem, check_ini, normalize_ini


def _read_file(path: str) -> str:
    """Read a file as UTF-8 text, raising OSError on failure."""
    return Path(path).read_text(encoding="utf-8")


def _format_problem(problem: Problem) -> str:
    """Format a problem with its line number for display."""
    if problem.line > 0:
        return f"{problem.line}: {problem.message}"
    return problem.message


def _cmd_check(args: argparse.Namespace) -> int:
    """Run the check command and return an exit code."""
    try:
        text = _read_file(args.file)
    except OSError as exc:
        print(f"error: cannot read {args.file!r}: {exc}", file=sys.stderr)
        return 2

    required: List[str] = []
    if args.require:
        required = [item.strip() for item in args.require.split(",") if item.strip()]

    problems = check_ini(text, required)
    if not problems:
        print(f"{args.file}: OK")
        return 0

    for problem in problems:
        print(f"{args.file}:{_format_problem(problem)}", file=sys.stderr)
    print(
        f"{args.file}: {len(problems)} problem(s) found",
        file=sys.stderr,
    )
    return 1


def _cmd_normalize(args: argparse.Namespace) -> int:
    """Run the normalize command and return an exit code."""
    try:
        text = _read_file(args.file)
    except OSError as exc:
        print(f"error: cannot read {args.file!r}: {exc}", file=sys.stderr)
        return 2

    sys.stdout.write(normalize_ini(text))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the CLI."""
    parser = argparse.ArgumentParser(
        prog="ini-doctor",
        description="Validate and normalize INI-style configuration files.",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    check_parser = subparsers.add_parser(
        "check",
        help="validate a file and report problems",
        description=(
            "Validate an INI file. Reports duplicate sections, duplicate keys, "
            "malformed lines and missing required keys with line numbers. "
            "Exits 1 when problems exist."
        ),
    )
    check_parser.add_argument("file", help="path to the INI file to check")
    check_parser.add_argument(
        "--require",
        metavar="KEYS",
        help="comma-separated required keys, e.g. 'section.key,other'",
    )
    check_parser.set_defaults(func=_cmd_check)

    normalize_parser = subparsers.add_parser(
        "normalize",
        help="print a canonical form of the file",
        description=(
            "Print a canonical form of the INI file: trimmed whitespace, "
            "lowercase keys, duplicate keys collapsed, single blank line "
            "between sections."
        ),
    )
    normalize_parser.add_argument("file", help="path to the INI file to normalize")
    normalize_parser.set_defaults(func=_cmd_normalize)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Entry point for the CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help(sys.stderr)
        return 2
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
