"""Core filtering and projection logic for JSON Lines records."""

from __future__ import annotations

import copy
import json
from collections.abc import Iterable, Iterator, Mapping as MappingABC
from dataclasses import dataclass
from typing import Any, Dict, Optional, Sequence, Tuple

MISSING = object()
NO_MATCH = object()
OPS = ("==", "!=", ">", ">=", "<", "<=", "contains")


class MalformedJSON(ValueError):
    """Raised when an input line is not valid JSON."""


def get_path(record: Any, path: str) -> Any:
    """Return the value at a dot-separated *path*, or ``MISSING``."""
    current = record
    for part in path.split("."):
        if isinstance(current, MappingABC):
            if part not in current:
                return MISSING
            current = current[part]
        elif isinstance(current, list) and part.isdigit():
            index = int(part)
            if index >= len(current):
                return MISSING
            current = current[index]
        else:
            return MISSING
    return current


def parse_value(text: str) -> Any:
    """Parse a CLI value as JSON when possible, otherwise keep it as text."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def compare(actual: Any, op: str, expected: Any) -> bool:
    """Compare *actual* to *expected* using a supported operator.

    Missing values never match, including with ``!=``.
    """
    if actual is MISSING:
        return False
    if op == "==":
        return actual == expected
    if op == "!=":
        return actual != expected
    if op == "contains":
        try:
            return expected in actual
        except TypeError:
            return False
    if op in (">", ">=", "<", "<="):
        try:
            if op == ">":
                return actual > expected
            if op == ">=":
                return actual >= expected
            if op == "<":
                return actual < expected
            return actual <= expected
        except TypeError:
            return False
    raise ValueError(f"unsupported operator: {op!r}")


@dataclass(frozen=True)
class Where:
    """A single filter condition."""

    path: str
    op: str
    value: Any


@dataclass(frozen=True)
class Query:
    """A filter and optional projection specification."""

    where: Optional[Where] = None
    select: Tuple[str, ...] = ()


def parse_where(path: str, op: str, value_text: str) -> Where:
    """Build a :class:`Where` from CLI-style arguments."""
    if op not in OPS:
        raise ValueError(f"unsupported operator: {op!r}")
    return Where(path=path, op=op, value=parse_value(value_text))


def parse_select(text: str) -> Tuple[str, ...]:
    """Split a comma-separated select list into paths."""
    return tuple(part.strip() for part in text.split(",") if part.strip())


def matches(record: Any, where: Optional[Where]) -> bool:
    """Return whether *record* satisfies *where*."""
    if where is None:
        return True
    return compare(get_path(record, where.path), where.op, where.value)


def _set_path(target: Dict[str, Any], parts: Sequence[str], value: Any) -> None:
    current = target
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            child = {}
            current[part] = child
        current = child
    current[parts[-1]] = copy.deepcopy(value)


def project(record: Any, paths: Sequence[str]) -> Any:
    """Return a nested object containing only the selected paths."""
    if not paths:
        return record
    out: Dict[str, Any] = {}
    for path in paths:
        parts = tuple(part for part in path.split(".") if part)
        if not parts:
            continue
        value = get_path(record, ".".join(parts))
        if value is not MISSING:
            _set_path(out, parts, value)
    return out


def project_flat(record: Any, paths: Sequence[str]) -> Dict[str, Any]:
    """Return selected values keyed by their original dot-separated paths."""
    out: Dict[str, Any] = {}
    for path in paths:
        value = get_path(record, path)
        if value is not MISSING:
            out[path] = copy.deepcopy(value)
    return out


def process_record(record: Any, query: Query) -> Any:
    """Filter and project one record, returning ``NO_MATCH`` when filtered out."""
    if not matches(record, query.where):
        return NO_MATCH
    if query.select:
        return project(record, query.select)
    return record


def iter_records(lines: Iterable[str], start_line: int = 1) -> Iterator[Any]:
    """Yield parsed records from JSONL *lines*, raising on malformed JSON."""
    for lineno, line in enumerate(lines, start_line):
        if not line.strip():
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError as exc:
            raise MalformedJSON(f"line {lineno}: {exc.msg}") from exc


def query(lines: Iterable[str], spec: Query) -> Iterator[Any]:
    """Yield records from *lines* that match *spec*."""
    for record in iter_records(lines):
        result = process_record(record, spec)
        if result is not NO_MATCH:
            yield result


__all__ = [
    "MISSING",
    "NO_MATCH",
    "OPS",
    "MalformedJSON",
    "Where",
    "Query",
    "get_path",
    "parse_value",
    "compare",
    "parse_where",
    "parse_select",
    "matches",
    "project",
    "project_flat",
    "process_record",
    "iter_records",
    "query",
]
