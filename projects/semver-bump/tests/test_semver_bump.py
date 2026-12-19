"""Tests for semver_bump core logic and CLI."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

from semver_bump import core

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def run_cli(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "semver_bump", *args],
        cwd=PROJECT_ROOT,
        input=stdin,
        capture_output=True,
        text=True,
    )


class TestParseVersion(unittest.TestCase):
    def test_parse_valid_versions(self) -> None:
        v = core.parse_version("1.2.3")
        self.assertEqual((v.major, v.minor, v.patch, v.prerelease), (1, 2, 3, None))
        self.assertEqual(str(v), "1.2.3")

        pre = core.parse_version("1.2.3-alpha.1")
        self.assertEqual(pre.prerelease, "alpha.1")
        self.assertEqual(str(pre), "1.2.3-alpha.1")

    def test_parse_invalid_versions(self) -> None:
        for bad in ["", "1.2", "1.2.3.4", "01.2.3", "1.2.3-", "v1.2.3", "1.2.3+build"]:
            with self.subTest(bad=bad):
                with self.assertRaises(core.InvalidVersionError):
                    core.parse_version(bad)


class TestCompareVersions(unittest.TestCase):
    def test_compare_core_parts(self) -> None:
        self.assertEqual(core.compare_versions(core.parse_version("1.0.0"), core.parse_version("2.0.0")), -1)
        self.assertEqual(core.compare_versions(core.parse_version("1.2.0"), core.parse_version("1.1.9")), 1)
        self.assertEqual(core.compare_versions(core.parse_version("1.2.3"), core.parse_version("1.2.3")), 0)

    def test_compare_prerelease_precedence(self) -> None:
        ordered = [
            "1.0.0-alpha",
            "1.0.0-alpha.1",
            "1.0.0-alpha.beta",
            "1.0.0-beta",
            "1.0.0-beta.2",
            "1.0.0-beta.11",
            "1.0.0-rc.1",
            "1.0.0",
        ]
        for i in range(len(ordered) - 1):
            a = core.parse_version(ordered[i])
            b = core.parse_version(ordered[i + 1])
            with self.subTest(a=ordered[i], b=ordered[i + 1]):
                self.assertEqual(core.compare_versions(a, b), -1)
                self.assertEqual(core.compare_versions(b, a), 1)


class TestBumpVersion(unittest.TestCase):
    def test_bump_parts(self) -> None:
        v = core.parse_version("1.2.3")
        self.assertEqual(str(core.bump_version(v, "major")), "2.0.0")
        self.assertEqual(str(core.bump_version(v, "minor")), "1.3.0")
        self.assertEqual(str(core.bump_version(v, "patch")), "1.2.4")

    def test_bump_prerelease_drops_prerelease(self) -> None:
        v = core.parse_version("1.2.3-rc.1")
        self.assertEqual(str(core.bump_version(v, "patch")), "1.2.4")

    def test_bump_invalid_part(self) -> None:
        with self.assertRaises(ValueError):
            core.bump_version(core.parse_version("1.2.3"), "build")


class TestSortVersions(unittest.TestCase):
    def test_sort_versions_ascending(self) -> None:
        versions = ["1.0.0", "1.0.0-alpha", "0.9.9", "1.0.0-beta.2", "1.0.0-beta.11"]
        self.assertEqual(
            core.sort_versions(versions),
            ["0.9.9", "1.0.0-alpha", "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0"],
        )


class TestCli(unittest.TestCase):
    def test_cli_compare(self) -> None:
        result = run_cli("compare", "1.0.0-alpha", "1.0.0")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "-1")

        result = run_cli("compare", "2.0.0", "1.9.9")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "1")

    def test_cli_bump(self) -> None:
        result = run_cli("bump", "1.2.3", "minor")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "1.3.0")

    def test_cli_sort(self) -> None:
        result = run_cli("sort", stdin="1.0.0\n0.1.0\n1.0.0-rc.1\n")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.splitlines(), ["0.1.0", "1.0.0-rc.1", "1.0.0"])

    def test_cli_invalid_version_exits_2(self) -> None:
        result = run_cli("compare", "1.2", "1.2.3")
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid version", result.stderr)

        result = run_cli("sort", stdin="1.2.3\nnot-a-version\n")
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid version", result.stderr)

    def test_cli_no_command_exits_2(self) -> None:
        result = run_cli()
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage", result.stderr.lower())


if __name__ == "__main__":
    unittest.main()
