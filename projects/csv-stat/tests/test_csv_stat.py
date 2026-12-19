from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

from csv_stat import core

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class CoreTests(unittest.TestCase):
    def test_compute_stats_numeric_and_text(self):
        rows = [["name", "age"], ["alice", "30"], ["bob", "25"], ["", "35"]]
        stats = core.compute_stats(rows)
        self.assertEqual([s.name for s in stats], ["name", "age"])

        name, age = stats
        self.assertFalse(name.numeric)
        self.assertEqual(name.count, 2)
        self.assertEqual(name.empty, 1)
        self.assertEqual(name.shortest, "bob")
        self.assertEqual(name.longest, "alice")

        self.assertTrue(age.numeric)
        self.assertEqual(age.count, 3)
        self.assertEqual(age.empty, 0)
        self.assertEqual(age.minimum, 25.0)
        self.assertEqual(age.maximum, 35.0)
        self.assertEqual(age.mean, 30.0)
        self.assertEqual(age.median, 30.0)

    def test_compute_stats_selected_columns_and_unknown(self):
        rows = [["a", "b", "c"], ["1", "x", "2"], ["3", "y", "4"]]
        stats = core.compute_stats(rows, columns=["c", "a"])
        self.assertEqual([s.name for s in stats], ["c", "a"])
        self.assertEqual(stats[0].mean, 3.0)
        self.assertEqual(stats[1].mean, 2.0)

        with self.assertRaises(ValueError) as ctx:
            core.compute_stats(rows, columns=["missing"])
        self.assertIn("missing", str(ctx.exception))

    def test_compute_stats_empty_input_and_short_rows(self):
        self.assertEqual(core.compute_stats([]), [])

        rows = [["a", "b"], ["1"], ["", "2"]]
        stats = core.compute_stats(rows)
        self.assertEqual(stats[0].count, 1)
        self.assertEqual(stats[0].empty, 1)
        self.assertEqual(stats[1].count, 1)
        self.assertEqual(stats[1].empty, 1)

    def test_analyze_csv_from_stream_and_json(self):
        stream = io.StringIO("x,y\n1,foo\n2,bar\n")
        stats = core.analyze_csv(stream)
        self.assertEqual(len(stats), 2)
        payload = json.loads(core.stats_to_json(stats))
        self.assertEqual(payload[0]["name"], "x")
        self.assertTrue(payload[0]["numeric"])
        self.assertEqual(payload[0]["mean"], 1.5)
        self.assertFalse(payload[1]["numeric"])
        self.assertEqual(payload[1]["shortest"], "bar")
        self.assertEqual(payload[1]["longest"], "foo")

    def test_format_stats_text(self):
        stats = core.compute_stats([["a", "b"], ["1", "hi"], ["3", "hello"]])
        text = core.format_stats(stats)
        self.assertIn("Column: a", text)
        self.assertIn("  mean: 2.0", text)
        self.assertIn("  median: 2.0", text)
        self.assertIn("Column: b", text)
        self.assertIn("  shortest: 'hi'", text)
        self.assertIn("  longest: 'hello'", text)


class CliTests(unittest.TestCase):
    def _run(self, *args, stdin=None):
        return subprocess.run(
            [sys.executable, "-m", "csv_stat", *args],
            cwd=PROJECT_ROOT,
            input=stdin,
            capture_output=True,
            text=True,
        )

    def test_cli_file_json_and_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "data.csv")
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write("name,age\nalice,30\nbob,25\n")

            result = self._run(path, "--columns", "age", "--json")
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(len(payload), 1)
            self.assertEqual(payload[0]["name"], "age")
            self.assertEqual(payload[0]["mean"], 27.5)

    def test_cli_stdin_text_output(self):
        result = self._run("-", stdin="a,b\n1,x\n3,y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Column: a", result.stdout)
        self.assertIn("  min: 1.0", result.stdout)
        self.assertIn("  max: 3.0", result.stdout)
        self.assertIn("Column: b", result.stdout)

    def test_cli_errors(self):
        missing = self._run(os.path.join(PROJECT_ROOT, "does-not-exist.csv"))
        self.assertEqual(missing.returncode, 1)
        self.assertIn("file not found", missing.stderr)

        bad_column = self._run("-", "--columns", "nope", stdin="a,b\n1,2\n")
        self.assertEqual(bad_column.returncode, 1)
        self.assertIn("Unknown column", bad_column.stderr)

        bad_columns_arg = self._run("-", "--columns", "a,,b", stdin="a,b\n1,2\n")
        self.assertEqual(bad_columns_arg.returncode, 2)


if __name__ == "__main__":
    unittest.main()
