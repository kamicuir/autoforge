from __future__ import annotations

import csv
import io
import statistics
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, TextIO, Union


@dataclass
class ColumnStats:
    """Statistics for a single CSV column."""

    name: str
    count: int = 0
    empty: int = 0
    numeric: bool = False
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    mean: Optional[float] = None
    median: Optional[float] = None
    shortest: Optional[str] = None
    longest: Optional[str] = None

    def to_dict(self) -> Dict[str, object]:
        """Return a JSON-serialisable dictionary of the statistics."""
        data: Dict[str, object] = {
            "name": self.name,
            "count": self.count,
            "empty": self.empty,
            "numeric": self.numeric,
        }
        if self.numeric:
            data.update(
                minimum=self.minimum,
                maximum=self.maximum,
                mean=self.mean,
                median=self.median,
            )
        else:
            data.update(shortest=self.shortest, longest=self.longest)
        return data


def _parse_float(value: str) -> Optional[float]:
    """Parse a string as a finite float, returning None on failure."""
    try:
        number = float(value)
    except ValueError:
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _length_key(value: str):
    """Sort key ordering values by length, then lexicographically."""
    return (len(value), value)


def _finalize(name: str, values: List[str]) -> ColumnStats:
    """Build statistics for a column from its non-empty values."""
    stats = ColumnStats(name=name, count=len(values))
    if not values:
        return stats

    numbers = [_parse_float(v) for v in values]
    if all(n is not None for n in numbers):
        numeric_values = [n for n in numbers if n is not None]
        stats.numeric = True
        stats.minimum = min(numeric_values)
        stats.maximum = max(numeric_values)
        stats.mean = statistics.fmean(numeric_values)
        stats.median = statistics.median(numeric_values)
    else:
        stats.shortest = min(values, key=_length_key)
        stats.longest = max(values, key=_length_key)
    return stats


def compute_stats(
    rows: Iterable[Sequence[str]],
    columns: Optional[Sequence[str]] = None,
) -> List[ColumnStats]:
    """Compute per-column statistics from a header row and data rows.

    ``rows`` must yield the header first, followed by data rows. If
    ``columns`` is given, only those column names are reported (in the
    requested order). Missing columns raise ``ValueError``.
    """
    iterator = iter(rows)
    try:
        header = list(next(iterator))
    except StopIteration:
        return []

    if columns is None:
        selected = list(header)
    else:
        selected = list(columns)
        missing = [c for c in selected if c not in header]
        if missing:
            raise ValueError(f"Unknown column(s): {', '.join(missing)}")

    indices = [header.index(name) for name in selected]
    buckets: Dict[str, List[str]] = {name: [] for name in selected}
    empties: Dict[str, int] = {name: 0 for name in selected}

    for row in iterator:
        for name, index in zip(selected, indices):
            value = row[index] if index < len(row) else ""
            if value == "":
                empties[name] += 1
            else:
                buckets[name].append(value)

    results: List[ColumnStats] = []
    for name in selected:
        stats = _finalize(name, buckets[name])
        stats.empty = empties[name]
        results.append(stats)
    return results


def read_csv_rows(source: Union[str, TextIO], delimiter: str = ",") -> List[List[str]]:
    """Read all rows from a file path, ``'-'`` for stdin, or a text stream."""
    if isinstance(source, str):
        if source == "-":
            import sys

            text = sys.stdin.read()
        else:
            with open(source, "r", encoding="utf-8", newline="") as handle:
                text = handle.read()
    else:
        text = source.read()
    return list(csv.reader(io.StringIO(text), delimiter=delimiter))


def analyze_csv(
    source: Union[str, TextIO],
    columns: Optional[Sequence[str]] = None,
    delimiter: str = ",",
) -> List[ColumnStats]:
    """Read CSV data from ``source`` and return per-column statistics."""
    rows = read_csv_rows(source, delimiter=delimiter)
    return compute_stats(rows, columns=columns)


def stats_to_json(stats: Sequence[ColumnStats]) -> str:
    """Serialise column statistics to a JSON string."""
    import json

    return json.dumps([s.to_dict() for s in stats], indent=2, sort_keys=False)


def format_stats(stats: Sequence[ColumnStats]) -> str:
    """Format column statistics as human-readable text."""
    lines: List[str] = []
    for s in stats:
        lines.append(f"Column: {s.name}")
        lines.append(f"  count: {s.count}")
        lines.append(f"  empty: {s.empty}")
        if s.numeric:
            lines.append(f"  min: {s.minimum}")
            lines.append(f"  max: {s.maximum}")
            lines.append(f"  mean: {s.mean}")
            lines.append(f"  median: {s.median}")
        else:
            lines.append(f"  shortest: {s.shortest!r}")
            lines.append(f"  longest: {s.longest!r}")
    return "\n".join(lines)
