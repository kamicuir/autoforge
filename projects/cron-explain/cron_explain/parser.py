"""Core cron parsing, description, and next-run calculation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Sequence, Tuple


class CronError(ValueError):
    """Raised when a cron expression is malformed."""


_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_WEEKDAYS = {
    "sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6,
}


@dataclass(frozen=True)
class CronExpression:
    """A parsed five-field cron expression."""

    minute: Tuple[int, ...]
    hour: Tuple[int, ...]
    day: Tuple[int, ...]
    month: Tuple[int, ...]
    weekday: Tuple[int, ...]


def _parse_value(token: str, names: Dict[str, int], low: int, high: int,
                 field: str) -> int:
    key = token.lower()
    if key in names:
        return names[key]
    try:
        value = int(token)
    except ValueError as exc:
        raise CronError(f"invalid {field} field: {token}") from exc
    if value < low or value > high:
        raise CronError(f"invalid {field} field: {token}")
    return value


def _parse_field(text: str, low: int, high: int, field: str,
                 names: Optional[Dict[str, int]] = None) -> Tuple[int, ...]:
    names = names or {}
    values = set()
    for part in text.split(","):
        if not part:
            raise CronError(f"invalid {field} field: {text}")
        step = 1
        base = part
        if "/" in part:
            base, step_text = part.split("/", 1)
            try:
                step = int(step_text)
            except ValueError as exc:
                raise CronError(f"invalid {field} step: {step_text}") from exc
            if step <= 0:
                raise CronError(f"invalid {field} step: {step_text}")
        if base == "*":
            start, end = low, high
        elif "-" in base:
            left, right = base.split("-", 1)
            start = _parse_value(left, names, low, high, field)
            end = _parse_value(right, names, low, high, field)
            if start > end:
                raise CronError(f"invalid {field} range: {base}")
        else:
            start = _parse_value(base, names, low, high, field)
            end = high if "/" in part else start
        values.update(range(start, end + 1, step))
    return tuple(sorted(values))


def parse(expression: str) -> CronExpression:
    """Parse a five-field cron expression."""
    fields = expression.split()
    if len(fields) != 5:
        raise CronError("expected 5 fields: minute hour day month weekday")
    minute = _parse_field(fields[0], 0, 59, "minute")
    hour = _parse_field(fields[1], 0, 23, "hour")
    day = _parse_field(fields[2], 1, 31, "day")
    month = _parse_field(fields[3], 1, 12, "month", _MONTHS)
    weekday = _parse_field(fields[4], 0, 6, "weekday", _WEEKDAYS)
    return CronExpression(minute, hour, day, month, weekday)


def _describe_values(values: Sequence[int], label: str) -> str:
    if len(values) == 1:
        return f"{label} {values[0]}"
    return f"{label} {','.join(str(v) for v in values)}"


def describe(expression: str) -> str:
    """Return a short human-readable description of a cron expression."""
    cron = parse(expression)
    parts = [
        _describe_values(cron.minute, "minute"),
        _describe_values(cron.hour, "hour"),
        _describe_values(cron.day, "day"),
        _describe_values(cron.month, "month"),
        _describe_values(cron.weekday, "weekday"),
    ]
    return ", ".join(parts)


def _matches(cron: CronExpression, moment: datetime) -> bool:
    return (
        moment.minute in cron.minute
        and moment.hour in cron.hour
        and moment.day in cron.day
        and moment.month in cron.month
        and ((moment.weekday() + 1) % 7) in cron.weekday
    )


def next_runs(expression: str, start: datetime, count: int = 1,
              limit_minutes: int = 366 * 24 * 60) -> List[datetime]:
    """Return the next matching datetimes at or after *start*."""
    if count < 1:
        raise CronError("count must be at least 1")
    cron = parse(expression)
    current = start.replace(second=0, microsecond=0)
    results: List[datetime] = []
    for _ in range(limit_minutes + 1):
        if _matches(cron, current):
            results.append(current)
            if len(results) == count:
                return results
        current += timedelta(minutes=1)
    raise CronError("no matching time found within search window")
