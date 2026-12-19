"""Tests for cron_explain."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime

from cron_explain import CronError, describe, next_runs, parse
from cron_explain.__main__ import main


class CronExplainTests(unittest.TestCase):
    def test_parse_basic_expression(self) -> None:
        cron = parse("*/15 9-17 * * 1-5")
        self.assertEqual(cron.minute, (0, 15, 30, 45))
        self.assertEqual(cron.hour, tuple(range(9, 18)))
        self.assertEqual(cron.weekday, (1, 2, 3, 4, 5))

    def test_parse_names_and_lists(self) -> None:
        cron = parse("0 0 1 jan,dec mon")
        self.assertEqual(cron.month, (1, 12))
        self.assertEqual(cron.weekday, (1,))

    def test_invalid_fields_raise(self) -> None:
        with self.assertRaises(CronError):
            parse("61 * * * *")
        with self.assertRaises(CronError):
            parse("* * * *")

    def test_describe(self) -> None:
        self.assertEqual(
            describe("0 6 * * *"),
            "minute 0, hour 6, day 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,"
            "18,19,20,21,22,23,24,25,26,27,28,29,30,31, month 1,2,3,4,5,6,7,8,"
            "9,10,11,12, weekday 0,1,2,3,4,5,6",
        )

    def test_next_runs_daily(self) -> None:
        start = datetime(2026, 12, 19, 0, 0, 0)
        runs = next_runs("0 6 * * *", start, count=3)
        self.assertEqual(
            [r.isoformat() for r in runs],
            [
                "2026-12-19T06:00:00",
                "2026-12-20T06:00:00",
                "2026-12-21T06:00:00",
            ],
        )

    def test_next_runs_weekday_filter(self) -> None:
        start = datetime(2026, 12, 19, 0, 0, 0)  # Saturday
        runs = next_runs("0 9 * * 1-5", start, count=2)
        self.assertEqual(
            [r.isoformat() for r in runs],
            ["2026-12-21T09:00:00", "2026-12-22T09:00:00"],
        )

    def test_cli_explain_and_next(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["explain", "0 6 * * *"])
        self.assertEqual(code, 0)
        self.assertIn("hour 6", out.getvalue())

        out = io.StringIO()
        with redirect_stdout(out):
            code = main([
                "next", "0 6 * * *", "--from", "2026-12-19T00:00:00", "--count", "2"
            ])
        self.assertEqual(code, 0)
        self.assertEqual(
            out.getvalue().splitlines(),
            ["2026-12-19T06:00:00", "2026-12-20T06:00:00"],
        )

    def test_cli_invalid_expression(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["next", "61 * * * *"])
        self.assertEqual(code, 2)
        self.assertIn("invalid minute field", err.getvalue())
