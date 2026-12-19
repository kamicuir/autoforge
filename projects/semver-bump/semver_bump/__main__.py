"""Command-line interface for semver-bump."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from .core import (
    InvalidVersionError,
    bump_version,
    compare_versions,
    parse_version,
    sort_versions,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="semver-bump",
        description="Work with semantic versions (major.minor.patch with optional -prerelease).",
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    p_compare = sub.add_parser(
        "compare",
        help="compare two versions and print -1, 0, or 1",
        description="Compare two semantic versions by SemVer precedence and print -1, 0, or 1.",
    )
    p_compare.add_argument("a", metavar="A", help="first version")
    p_compare.add_argument("b", metavar="B", help="second version")

    p_bump = sub.add_parser(
        "bump",
        help="bump a version's major, minor, or patch part",
        description="Increment the given part of a version and print the result.",
    )
    p_bump.add_argument("version", metavar="VERSION", help="version to bump")
    p_bump.add_argument(
        "part",
        metavar="PART",
        choices=("major", "minor", "patch"),
        help="part to increment: major, minor, or patch",
    )

    sub.add_parser(
        "sort",
        help="read versions from stdin and print them in ascending order",
        description="Read one version per line from stdin and print them in ascending SemVer order.",
    )

    return parser


def _cmd_compare(args: argparse.Namespace) -> int:
    a = parse_version(args.a)
    b = parse_version(args.b)
    print(compare_versions(a, b))
    return 0


def _cmd_bump(args: argparse.Namespace) -> int:
    version = parse_version(args.version)
    print(bump_version(version, args.part))
    return 0


def _cmd_sort() -> int:
    lines = [line.strip() for line in sys.stdin if line.strip()]
    for version in sort_versions(lines):
        print(version)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help(sys.stderr)
        return 2
    try:
        if args.command == "compare":
            return _cmd_compare(args)
        if args.command == "bump":
            return _cmd_bump(args)
        if args.command == "sort":
            return _cmd_sort()
    except InvalidVersionError as exc:
        print(f"semver-bump: error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"semver-bump: error: {exc}", file=sys.stderr)
        return 2
    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
