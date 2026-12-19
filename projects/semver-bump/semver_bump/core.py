"""Core semantic version parsing, comparison, and bumping logic."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

_VERSION_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)


class InvalidVersionError(ValueError):
    """Raised when a string is not a valid semantic version."""


@dataclass(frozen=True)
class Version:
    """A parsed semantic version: major.minor.patch with optional prerelease."""

    major: int
    minor: int
    patch: int
    prerelease: Optional[str] = None

    def __str__(self) -> str:
        base = f"{self.major}.{self.minor}.{self.patch}"
        return f"{base}-{self.prerelease}" if self.prerelease else base


def parse_version(text: str) -> Version:
    """Parse a semantic version string, raising InvalidVersionError if invalid."""
    if not isinstance(text, str):
        raise InvalidVersionError(f"invalid version: {text!r}")
    match = _VERSION_RE.match(text.strip())
    if not match:
        raise InvalidVersionError(f"invalid version: {text!r}")
    major, minor, patch, pre = match.groups()
    return Version(int(major), int(minor), int(patch), pre)


def _prerelease_key(pre: Optional[str]) -> Tuple[int, Tuple[Tuple[int, object], ...]]:
    """Build a sort key for prerelease identifiers per SemVer precedence rules."""
    if pre is None:
        return (1, ())
    parts: List[Tuple[int, object]] = []
    for ident in pre.split("."):
        if ident.isdigit():
            parts.append((0, int(ident)))
        else:
            parts.append((1, ident))
    return (0, tuple(parts))


def compare_versions(a: Version, b: Version) -> int:
    """Return -1, 0, or 1 comparing two versions by SemVer precedence."""
    core_a = (a.major, a.minor, a.patch)
    core_b = (b.major, b.minor, b.patch)
    if core_a != core_b:
        return -1 if core_a < core_b else 1
    key_a = _prerelease_key(a.prerelease)
    key_b = _prerelease_key(b.prerelease)
    if key_a == key_b:
        return 0
    return -1 if key_a < key_b else 1


def bump_version(version: Version, part: str) -> Version:
    """Return a new Version with the given part (major|minor|patch) incremented."""
    if part == "major":
        return Version(version.major + 1, 0, 0)
    if part == "minor":
        return Version(version.major, version.minor + 1, 0)
    if part == "patch":
        return Version(version.major, version.minor, version.patch + 1)
    raise ValueError(f"invalid part: {part!r} (expected major, minor, or patch)")


def sort_versions(versions: Iterable[str]) -> List[str]:
    """Parse and sort version strings in ascending SemVer order, returning strings."""
    parsed = [parse_version(v) for v in versions]
    parsed.sort(key=lambda v: (v.major, v.minor, v.patch, _prerelease_key(v.prerelease)))
    return [str(v) for v in parsed]
