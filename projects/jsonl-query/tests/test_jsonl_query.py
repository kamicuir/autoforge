import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
from jsonl_query import core


class CoreTests(unittest.TestCase):
    def test_get_path_nested_list_and_missing(self):
        record = {"user": {"name": "Ada", "age": 30}, "tags": ["a", "b"]}
        self.assertEqual(core.get_path(record, "user.age"), 30)
        self.assertEqual(core.get_path(record, "tags.1"), "b")
        self.assertIs(core.get_path(record, "user.missing"), core.MISSING)
        self.assertIs(core.get_path(record, "user.age.deeper"), core.MISSING)

    def test_parse_value(self):
        self.assertEqual(core.parse_value("18"), 18)
        self.assertIs(core.parse_value("true"), True)
        self.assertEqual(core.parse_value('"Ada"'), "Ada")
        self.assertEqual(core.parse_value("Ada"), "Ada")

    def test_compare_operators_and_missing(self):
        self.assertTrue(core.compare(5, ">=", 5))
        self.assertFalse(core.compare(5, ">", 5))
        self.assertTrue(core.compare("hello", "contains", "ell"))
        self.assertFalse(core.compare(core.MISSING, "!=", 1))
        self.assertFalse(core.compare(1, ">", "a"))
        with self.assertRaises(ValueError):
            core.compare(1, "~", 1)

    def test_parse_where_and_select(self):
        self.assertEqual(core.parse_where("user.age", ">=", "18"),
                         core.Where("user.age", ">=", 18))
        self.assertEqual(core.parse_select(" user.name, user.age ,, "),
                         ("user.name", "user.age"))
        with self.assertRaises(ValueError):
            core.parse_where("x", "~", "1")

    def test_project_and_project_flat(self):
        record = {"user": {"name": "Ada", "age": 30}, "id": 7}
        self.assertEqual(core.project(record, ("user.name", "missing")),
                         {"user": {"name": "Ada"}})
        self.assertEqual(core.project_flat(record, ("user.name", "id", "missing")),
                         {"user.name": "Ada", "id": 7})
        self.assertIs(core.project(record, ()), record)

    def test_process_record_and_query(self):
        spec = core.Query(where=core.Where("age", ">=", 18), select=("name",))
        self.assertEqual(core.process_record({"name": "Ada", "age": 30}, spec),
                         {"name": "Ada"})
        self.assertIs(core.process_record({"name": "Kid", "age": 10}, spec),
                      core.NO_MATCH)
        lines = ['{"name": "Ada", "age": 30}\n', "\n", '{"name": "Kid", "age": 10}\n']
        self.assertEqual(list(core.query(lines, spec)), [{"name": "Ada"}])

    def test_iter_records_reports_malformed_line(self):
        with self.assertRaises(core.MalformedJSON) as ctx:
            list(core.iter_records(['{"a": 1}\n', "not json\n"]))
        self.assertIn("line 2", str(ctx.exception))


class CLITests(unittest.TestCase):
    def test_cli_filter_and_select(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "data.jsonl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write('{"user": {"name": "Ada", "age": 30}}\n')
                handle.write('{"user": {"name": "Kid", "age": 10}}\n')
                handle.write('{"user": {"name": "Bob", "age": 40}}\n')
            proc = subprocess.run(
                [sys.executable, "-m", "jsonl_query", path, "--where",
                 "user.age", ">=", "18", "--select", "user.name,user.age"],
                cwd=PROJECT_ROOT, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            results = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
            self.assertEqual(results, [
                {"user": {"name": "Ada", "age": 30}},
                {"user": {"name": "Bob", "age": 40}},
            ])

    def test_cli_malformed_json_exits_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.jsonl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write('{"a": 1}\n')
                handle.write("{bad}\n")
            proc = subprocess.run([sys.executable, "-m", "jsonl_query", path],
                                  cwd=PROJECT_ROOT, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("malformed JSON", proc.stderr)


if __name__ == "__main__":
    unittest.main()
