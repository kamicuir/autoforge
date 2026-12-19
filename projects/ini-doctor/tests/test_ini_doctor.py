import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ini_doctor import core

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class IniDoctorTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def _run(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "ini_doctor", *args],
            cwd=str(PROJECT_ROOT), capture_output=True, text=True,
        )

    def _write(self, name, text):
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_parse_reports_malformed_lines(self):
        text = "; comment\n[server]\n Host = example.com \n=bad\n[]\nlate = 2\nnot a pair\n"
        sections, problems = core.parse_ini(text)
        self.assertEqual(len(sections), 1)
        self.assertEqual((sections[0].name, sections[0].line), ("server", 2))
        self.assertEqual(sections[0].entries, [("Host", "example.com", 3)])
        self.assertEqual(
            [(p.line, p.message) for p in problems],
            [(4, "empty key"), (5, "empty section name"),
             (6, "key outside of any section"),
             (7, "malformed line: 'not a pair'")],
        )

    def test_check_reports_duplicates_and_missing_required(self):
        text = "[a]\nx = 1\nx = 2\n[a]\ny = 3\n"
        problems = core.check_ini(text, ["a.z", "x", "b"])
        self.assertEqual(
            [(p.line, p.message) for p in problems],
            [(0, "missing required key 'b'"),
             (0, "missing required key 'z' in [a]"),
             (3, "duplicate key 'x' in [a] (first at line 2)"),
             (4, "duplicate section [a] (first at line 1)")],
        )

    def test_check_clean_file_has_no_problems(self):
        text = "[main]\nkey = value\n"
        self.assertEqual(core.check_ini(text), [])
        self.assertEqual(core.check_ini(text, ["main.key", "key"]), [])

    def test_normalize_ini(self):
        text = ("; comment\n[Server]\n Host = example.com \n PORT = 8080 \n"
                " host = other \nempty =\n\n[db]\nUser = admin\n")
        expected = ("[Server]\nhost = example.com\nport = 8080\nempty\n\n"
                    "[db]\nuser = admin\n")
        self.assertEqual(core.normalize_ini(text), expected)
        self.assertEqual(core.normalize_ini("; only comments\n\n"), "")

    def test_cli_check_ok(self):
        path = self._write("ok.ini", "[main]\nkey = value\n")
        result = self._run("check", str(path))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, f"{path}: OK\n")
        self.assertEqual(result.stderr, "")

    def test_cli_check_reports_problems(self):
        path = self._write("bad.ini", "[main]\nkey = 1\nkey = 2\nbad line\n")
        result = self._run("check", str(path), "--require", "main.missing")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            result.stderr,
            f"{path}:missing required key 'missing' in [main]\n"
            f"{path}:3: duplicate key 'key' in [main] (first at line 2)\n"
            f"{path}:4: malformed line: 'bad line'\n"
            f"{path}: 3 problem(s) found\n",
        )

    def test_cli_normalize(self):
        path = self._write("in.ini", "[B]\n Key = Value \n")
        result = self._run("normalize", str(path))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "[B]\nkey = Value\n")
        self.assertEqual(result.stderr, "")

    def test_cli_missing_file(self):
        path = self.tmp / "missing.ini"
        result = self._run("check", str(path))
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn(f"error: cannot read {str(path)!r}:", result.stderr)


if __name__ == "__main__":
    unittest.main()
