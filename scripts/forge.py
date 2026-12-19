#!/usr/bin/env python3
"""Forge one new project with an LLM, verify it, and publish it.

The script asks an OpenAI-compatible chat completions endpoint for a complete
small Python project (JSON), validates the response, writes it under
``projects/<slug>/``, runs the generated unit tests and a CLI smoke test, asks
the model to repair the project if anything fails, updates the root README
index, commits and pushes, and writes a JSON/Markdown report.

Environment:
  BEICHEN_API_KEY (or AI_API_KEY)   API key for the model endpoint
  AI_API_BASE                       default https://api.beichenapi.com/v1
  AI_MODEL                          default deepseek-v4.1-flash
  GITHUB_TOKEN                      token with contents: write on the repo
  GITHUB_REPOSITORY                 owner/name of the forge repository
  GITHUB_SERVER_URL, GITHUB_RUN_ID  used to build the run URL in reports

Usage:
  python scripts/forge.py [--report-dir forge-report]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
PROJECTS_DIR = ROOT / "projects"
README_PATH = ROOT / "README.md"
README_START = "<!-- PROJECTS:START -->"
README_END = "<!-- PROJECTS:END -->"

API_BASE = (os.environ.get("AI_API_BASE") or "https://api.beichenapi.com/v1").rstrip("/")
API_KEY = os.environ.get("BEICHEN_API_KEY") or os.environ.get("AI_API_KEY") or ""
MODEL = os.environ.get("AI_MODEL") or "deepseek-v4.1-flash"

SLUG_RE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+){1,3}$")
PATH_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*$")
TOPIC_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,24}$")
ALLOWED_EXTS = {".py", ".md", ".txt", ".toml", ".json", ".cfg", ".ini", ".yml", ".yaml"}
MAX_FILES = 30
MAX_FILE_BYTES = 150_000
MAX_TOTAL_BYTES = 450_000
MAX_ROUNDS = 3
MIN_TESTS = 3

LICENSE_TEXT = """MIT License

Copyright (c) 2026 kamicuir

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

BRIEFS = [
    {
        "slug": "ini-doctor",
        "title": "INI Doctor",
        "brief": "Validate and normalize INI-style configuration files. CLI: `check FILE [--require key1,key2]` "
                 "reports duplicate sections/keys, malformed lines and missing required keys with line numbers and "
                 "exits 1 when problems exist; `normalize FILE` prints a canonical form (trimmed whitespace, "
                 "lowercase keys, single blank line between sections).",
    },
    {
        "slug": "csv-stat",
        "title": "CSV Stat",
        "brief": "Print per-column statistics for CSV data. CLI: `csv-stat FILE [--columns a,b] [--json]` reads a "
                 "header row and reports for each column: count, empty count, numeric min/max/mean/median when "
                 "numeric, otherwise shortest/longest value; supports `-` for stdin.",
    },
    {
        "slug": "semver-bump",
        "title": "Semver Bump",
        "brief": "Work with semantic versions (major.minor.patch with optional -prerelease). CLI: `compare A B` "
                 "prints -1/0/1; `bump VERSION part` prints the bumped version where part is major|minor|patch; "
                 "`sort` reads versions from stdin and prints them in ascending order; invalid versions exit 2 "
                 "with a clear message.",
    },
    {
        "slug": "jsonl-query",
        "title": "JSONL Query",
        "brief": "Filter and project JSON Lines records. CLI: `jsonl-query FILE [--where PATH OP VALUE] "
                 "[--select PATH1,PATH2]` where PATH is dot-separated (e.g. user.age), OP is one of ==,!=,>,>=,<,<=,contains; "
                 "prints matching records as JSON lines and exits 1 on malformed JSON input.",
    },
    {
        "slug": "slug-forge",
        "title": "Slug Forge",
        "brief": "Turn arbitrary titles into clean URL slugs. CLI: `slugify TEXT...` lowercases, transliterates common "
                 "accented Latin letters, replaces runs of non-alphanumerics with single hyphens and trims hyphens; "
                 "supports `--max-len N` and `--unique` (adds -2, -3 suffixes for duplicate inputs).",
    },
    {
        "slug": "diffstat-lite",
        "title": "Diffstat Lite",
        "brief": "Summarize unified diff text. CLI: `diffstat-lite [FILE] [--json]` reads a unified diff from a file or "
                 "stdin and prints one row per changed file with added/removed line counts and hunk count, plus a "
                 "total; handles new and deleted files (`--- /dev/null`, `+++ /dev/null`).",
    },
    {
        "slug": "cidr-split",
        "title": "CIDR Split",
        "brief": "IPv4 CIDR calculator. CLI: `cidr-split CIDR [--subnets N] [--json]` prints network address, netmask, "
                 "broadcast, usable host range and host count; with `--subnets N` splits the block into N equal "
                 "power-of-two subnets and lists them; invalid input exits 2.",
    },
    {
        "slug": "logfmt-parse",
        "title": "Logfmt Parse",
        "brief": "Convert logfmt lines (key=value pairs) into JSON. CLI: `logfmt-parse [FILE]` parses each line into a "
                 "JSON object, handling quoted values with escapes and bare keys (value true); malformed pairs are "
                 "reported on stderr with line numbers and `--strict` exits 1 on malformed input.",
    },
    {
        "slug": "env-diff",
        "title": "Env Diff",
        "brief": "Compare two .env files. CLI: `env-diff OLD NEW [--mask]` reports keys added, removed and changed "
                 "(OLD -> NEW) in clear sections; `--mask` hides values of keys containing SECRET, TOKEN, KEY or "
                 "PASSWORD; blank lines and `#` comments are ignored.",
    },
    {
        "slug": "duration-tool",
        "title": "Duration Tool",
        "brief": "Parse and format human durations. CLI: `parse TEXT...` converts strings like 1h30m, 2d4h, 45s, 1w "
                 "to total seconds; `format SECONDS` prints a compact human form; `add A B` and `sub A B` combine "
                 "durations; invalid input exits 2.",
    },
    {
        "slug": "backoff-plan",
        "title": "Backoff Plan",
        "brief": "Compute deterministic retry backoff schedules. CLI: `plan --attempts N --base S [--factor F] "
                 "[--cap C] [--seed K]` prints the delay in seconds for each attempt and the cumulative total; with a "
                 "seed, jitter is deterministic (reproducible) using a simple documented PRNG.",
    },
    {
        "slug": "table-align",
        "title": "Table Align",
        "brief": "Align pipe-separated text tables into GitHub-flavoured Markdown tables. CLI: `table-align [FILE] "
                 "[--pad]` trims cells, pads columns to equal width (display width, counting wide CJK characters as "
                 "two columns) and emits a header separator row; malformed rows with inconsistent column counts exit 1.",
    },
]

SYSTEM_PROMPT = """You are a staff open-source engineer who implements small, polished, genuinely useful Python tools.

Return ONE brand-new project as a single strict JSON object (no markdown fences, no commentary) with exactly this shape:
{
  "slug": "kebab-case-name",
  "title": "Short Human Title",
  "tagline": "One sentence pitch (at most 120 characters)",
  "description": "Two or three sentences about what it does and who it is for",
  "topics": ["python", "cli", "..."],
  "files": {
    "README.md": "full markdown",
    "LICENSE": "full MIT license text",
    "<package>/__init__.py": "...",
    "<package>/__main__.py": "...",
    "<package>/<module>.py": "...",
    "tests/__init__.py": "",
    "tests/test_<name>.py": "..."
  }
}

Hard requirements:
1. Python 3.9+ standard library ONLY. No third-party imports, no network access, no installs needed.
2. slug: 2-4 kebab-case words (lowercase letters, digits, single hyphens), e.g. "ini-doctor". The package directory must be the slug with hyphens replaced by underscores. It must contain __init__.py and __main__.py so `python -m <package> --help` works from the project directory.
3. The tool must be runnable as `python -m <package> ...` with argparse, a meaningful --help (including a "usage:" line) and a genuinely useful command-line interface. Prefer tools with real algorithmic or systems substance (parsers, encoders, diffing, scheduling, data validation, terminal utilities) over thin wrappers or trivial toys.
4. Deterministic and self-contained: tests must not touch the network, must not depend on the current clock, timezone or locale, and must only write inside tempfile directories.
5. Tests: tests/__init__.py plus ONE tests/test_<name>.py module with 6-8 unittest test methods covering the core logic and edge cases through public functions and CLI invocations. Assert only behaviour your implementation actually provides. They must pass with `python -m unittest discover -s tests -t .` run from the project directory.
6. README.md (25-40 lines): title, one-line pitch, why it exists, features, quick start with realistic copy-pasteable examples whose output matches what the commands really print, how it works (brief), tests, MIT license note. No external images and no links to files that do not exist.
7. LICENSE: the full MIT License text, Copyright (c) 2026 kamicuir.
8. No placeholders, TODOs, ellipses, pseudo-code or incomplete files. Every file must be complete and runnable as-is.
9. You will be given a concrete PROJECT TO BUILD with a slug, title and brief: implement that project faithfully, use the given slug and title, and do not substitute a different idea.
10. Clean, well-structured code: type hints, docstrings, small functions, clear error messages, proper exit codes.
11. Be compact: 2 Python modules totaling 130-220 lines, one test module, a short README. The whole JSON must stay under about 10000 characters so the response finishes quickly and completely; never pad with repetitive tests or long prose.
12. Before answering, trace every test against your implementation line by line and fix any mismatch.

Output only the JSON object.
"""


class ForgeError(RuntimeError):
    """Raised when a project cannot be generated, verified or published."""


class TruncatedOutput(ForgeError):
    """Raised when the model stops because it hit the output token limit."""

    def __init__(self, message: str, content: str) -> None:
        super().__init__(message)
        self.content = content


def _redact(text: str) -> str:
    out = str(text)
    for secret in (API_KEY, os.environ.get("GITHUB_TOKEN", "")):
        if secret and len(secret) > 6:
            out = out.replace(secret, "***")
    return out


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tail(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else "..." + text[-limit:]


# --------------------------------------------------------------------------- #
# Model access
# --------------------------------------------------------------------------- #


def chat(messages: List[dict], max_tokens: int = 10000, temperature: float = 0.5,
         timeout: float = 250.0, attempts: int = 2) -> str:
    """Call the chat completions endpoint (streaming) and return the full content."""
    if not API_KEY:
        raise ForgeError("BEICHEN_API_KEY is not configured")
    payload = {
        "model": MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": True,
        # The relay cuts requests at ~300s and the model reasons for minutes
        # on complex prompts unless thinking is fully disabled (both fields
        # are required for this endpoint).
        "thinking": {"type": "disabled"},
        "reasoning_effort": "none",
    }
    data = json.dumps(payload).encode("utf-8")
    last_error = ""
    for attempt in range(1, attempts + 1):
        request = urllib.request.Request(
            API_BASE + "/chat/completions",
            data=data,
            headers={
                "Authorization": "Bearer " + API_KEY,
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
            },
            method="POST",
        )
        chunks: List[str] = []
        finish_reason: Optional[str] = None
        started = time.time()
        reported = 0
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                for raw_line in response:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    body = line[5:].strip()
                    if body == "[DONE]":
                        break
                    try:
                        event = json.loads(body)
                    except ValueError:
                        continue
                    choices = event.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    piece = delta.get("content")
                    if isinstance(piece, str) and piece:
                        chunks.append(piece)
                    if choices[0].get("finish_reason"):
                        finish_reason = choices[0]["finish_reason"]
                    received = sum(len(part) for part in chunks)
                    if received - reported >= 4000:
                        reported = received
                        print("  ... %d chars received (%.0fs)" % (received, time.time() - started), flush=True)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            last_error = "HTTP %s: %s" % (exc.code, _tail(detail, 500))
            if exc.code not in (408, 409, 429) and exc.code < 500:
                raise ForgeError("model request failed (%s)" % last_error)
            if attempt < attempts:
                time.sleep(5 * attempt)
            continue
        except (TimeoutError, OSError) as exc:
            partial = "".join(chunks)
            if partial:
                raise TruncatedOutput(
                    "model stream was interrupted after %.0fs (%s) before the answer finished; "
                    "the project must be more compact so it completes in time" % (time.time() - started, type(exc).__name__),
                    partial,
                )
            last_error = "%s: %s" % (type(exc).__name__, exc)
            if attempt < attempts:
                time.sleep(5 * attempt)
            continue
        content = "".join(chunks)
        print(
            "  model stream finished: %d chars in %.1fs (finish_reason=%s, attempt %d)"
            % (len(content), time.time() - started, finish_reason, attempt),
            flush=True,
        )
        if finish_reason == "length":
            raise TruncatedOutput(
                "model output was cut off at the token limit (finish_reason=length); "
                "the project must be more compact so the JSON stays complete",
                content,
            )
        if finish_reason is None:
            raise TruncatedOutput(
                "model stream ended without a finish_reason (cut off before completion); "
                "the project must be more compact so the JSON stays complete",
                content,
            )
        if not content.strip():
            raise ForgeError("model returned empty content (finish_reason=%s)" % finish_reason)
        return content
    raise ForgeError("model request failed after %d attempts (%s)" % (attempts, _redact(last_error)))


# --------------------------------------------------------------------------- #
# Project spec parsing and validation
# --------------------------------------------------------------------------- #


def extract_json(text: str) -> dict:
    """Parse a project JSON object from a model response.

    Tolerates code fences and leading prose (some model endpoints mirror the
    reasoning text into the content stream before the final answer).
    """
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    try:
        obj = json.loads(stripped)
        if isinstance(obj, dict):
            return obj
    except ValueError:
        pass
    decoder = json.JSONDecoder()
    index = stripped.find("{")
    while index >= 0:
        try:
            obj, end = decoder.raw_decode(stripped, index)
        except ValueError:
            index = stripped.find("{", index + 1)
            continue
        if isinstance(obj, dict) and ("files" in obj or "slug" in obj):
            return obj
        index = stripped.find("{", max(end, index + 1))
    if stripped.find("{") < 0:
        raise ValueError("response does not contain a JSON object")
    raise ValueError("could not parse a project JSON object from the response")


def validate_spec(spec: object, existing_slugs: set) -> List[str]:
    """Return a list of problems with a generated project spec (empty if valid)."""
    if not isinstance(spec, dict):
        return ["response is not a JSON object"]
    errors: List[str] = []
    slug = spec.get("slug")
    if not isinstance(slug, str) or not SLUG_RE.match(slug) or len(slug) > 40:
        errors.append("slug must be 2-4 kebab-case words matching [a-z][a-z0-9]*(-[a-z0-9]+){1,3}")
        slug = ""
    elif slug in existing_slugs:
        errors.append("slug %r already exists; choose a different project" % slug)

    for field, lo, hi in (("title", 3, 80), ("tagline", 10, 140), ("description", 20, 500)):
        value = spec.get(field)
        if not isinstance(value, str) or not (lo <= len(value.strip()) <= hi):
            errors.append("%s must be a string of %d-%d characters" % (field, lo, hi))

    topics = spec.get("topics")
    if not isinstance(topics, list) or not (1 <= len(topics) <= 8):
        errors.append("topics must be a list of 1-8 lowercase tags")
    else:
        for topic in topics:
            if not isinstance(topic, str) or not TOPIC_RE.match(topic):
                errors.append("invalid topic %r (lowercase letters, digits and hyphens only)" % (topic,))
                break

    files = spec.get("files")
    if not isinstance(files, dict) or not files:
        errors.append("files must be a non-empty object mapping relative paths to file contents")
        return errors
    if len(files) > MAX_FILES:
        errors.append("too many files (%d > %d)" % (len(files), MAX_FILES))
    total = 0
    for name, content in files.items():
        if not isinstance(name, str) or not isinstance(content, str):
            errors.append("every file entry must map a string path to string content")
            continue
        if name.startswith("/") or "\\" in name or not PATH_RE.match(name) or any(
            segment in ("", ".", "..") for segment in name.split("/")
        ):
            errors.append("unsafe file path %r" % name)
            continue
        if len(name) > 120:
            errors.append("file path too long: %r" % name[:60])
            continue
        if name != "LICENSE" and Path(name).suffix.lower() not in ALLOWED_EXTS:
            errors.append("file %r has a disallowed extension (allowed: %s)" % (name, ", ".join(sorted(ALLOWED_EXTS))))
            continue
        size = len(content.encode("utf-8"))
        if size == 0 and name != "tests/__init__.py":
            errors.append("file %r is empty" % name)
        if size > MAX_FILE_BYTES:
            errors.append("file %r is too large (%d bytes)" % (name, size))
        total += size
    if total > MAX_TOTAL_BYTES:
        errors.append("project is too large (%d bytes > %d)" % (total, MAX_TOTAL_BYTES))

    readme = files.get("README.md")
    if not isinstance(readme, str) or len(readme.strip()) < 500:
        errors.append("files must include a complete README.md (at least 25 lines)")

    pkg = slug.replace("-", "_") if slug else ""
    if pkg:
        if pkg + "/__init__.py" not in files:
            errors.append("files must include %s/__init__.py" % pkg)
        if pkg + "/__main__.py" not in files:
            errors.append("files must include %s/__main__.py so `python -m %s --help` works" % (pkg, pkg))
        if not any(
            name.startswith(pkg + "/") and name.endswith(".py") and name not in (pkg + "/__init__.py", pkg + "/__main__.py")
            for name in files
        ):
            errors.append("files must include the implementation modules under %s/" % pkg)
    if "tests/__init__.py" not in files:
        errors.append("files must include tests/__init__.py")
    if not any(name.startswith("tests/test_") and name.endswith(".py") for name in files):
        errors.append("files must include at least one tests/test_*.py module")
    return errors


# --------------------------------------------------------------------------- #
# Workspace helpers
# --------------------------------------------------------------------------- #


def load_projects() -> List[dict]:
    projects: List[dict] = []
    if not PROJECTS_DIR.is_dir():
        return projects
    for entry in sorted(PROJECTS_DIR.iterdir()):
        if not entry.is_dir():
            continue
        meta_path = entry / "meta.json"
        meta: dict = {"slug": entry.name}
        if meta_path.exists():
            try:
                meta.update(json.loads(meta_path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        meta.setdefault("title", entry.name)
        meta.setdefault("tagline", "")
        meta.setdefault("created_at", "")
        projects.append(meta)
    return projects


def pick_brief(existing: List[dict]) -> Optional[dict]:
    used = {item.get("slug") for item in existing}
    for brief in BRIEFS:
        if brief["slug"] not in used:
            return brief
    return None


def build_user_prompt(existing: List[dict], date_str: str, brief: Optional[dict]) -> str:
    if brief:
        return (
            "Create the next project for the autoforge repository (today is %s).\n\n"
            "PROJECT TO BUILD:\n- slug: %s\n- title: %s\n- brief: %s\n\n"
            "Implement this brief faithfully and output the JSON object now."
            % (date_str, brief["slug"], brief["title"], brief["brief"])
        )
    if existing:
        listing = "\n".join(
            "- %s: %s" % (item.get("slug", "?"), item.get("tagline") or item.get("description", ""))
            for item in existing
        )
    else:
        listing = "(none yet)"
    return (
        "Create the next project for the autoforge repository (today is %s).\n\n"
        "EXISTING PROJECTS (do not duplicate or lightly repackage them):\n%s\n\n"
        "Pick a fresh, compact idea from a different area (developer tooling, text and data formats, "
        "CLI productivity, encoding, algorithms, testing, file organisation, ...). "
        "Output the JSON object now." % (date_str, listing)
    )


def write_project(spec: dict) -> Path:
    slug = spec["slug"]
    project_dir = PROJECTS_DIR / slug
    if project_dir.exists():
        raise ForgeError("project directory already exists: %s" % project_dir)
    project_dir.mkdir(parents=True)
    files: Dict[str, str] = dict(spec["files"])
    if not any(name.upper().startswith("LICENSE") for name in files):
        files["LICENSE"] = LICENSE_TEXT
    for name, content in files.items():
        target = project_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
    return project_dir


def write_meta(spec: dict, tests: int, created_at: str) -> None:
    project_dir = PROJECTS_DIR / spec["slug"]
    files = sorted(
        str(path.relative_to(project_dir)).replace("\\", "/")
        for path in project_dir.rglob("*")
        if path.is_file() and path.name != "meta.json"
    )
    meta = {
        "slug": spec["slug"],
        "title": spec["title"],
        "tagline": spec["tagline"],
        "description": spec["description"],
        "topics": spec["topics"],
        "created_at": created_at,
        "model": MODEL,
        "tests": tests,
        "files": files,
    }
    (project_dir / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def clean_caches(project_dir: Path) -> None:
    for cache in list(project_dir.rglob("__pycache__")):
        shutil.rmtree(cache, ignore_errors=True)
    for compiled in list(project_dir.rglob("*.pyc")):
        try:
            compiled.unlink()
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# Verification
# --------------------------------------------------------------------------- #


def _run(args: List[str], cwd: Path, timeout: int) -> Tuple[int, str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return 124, "timed out after %d seconds" % timeout
    return proc.returncode, ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()


def run_project_checks(project_dir: Path, slug: str) -> Tuple[int, List[str]]:
    pkg = slug.replace("-", "_")
    problems: List[str] = []
    code, output = _run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-v"],
        project_dir,
        180,
    )
    match = re.search(r"Ran (\d+) tests?", output)
    tests = int(match.group(1)) if match else 0
    if code != 0:
        problems.append("unit tests failed (exit %d):\n%s" % (code, _tail(output, 2500)))
    elif tests < MIN_TESTS:
        problems.append("expected at least %d passing unit tests, found %d" % (MIN_TESTS, tests))
    else:
        help_code, help_output = _run([sys.executable, "-m", pkg, "--help"], project_dir, 60)
        if help_code != 0:
            problems.append(
                "`python -m %s --help` failed (exit %d):\n%s" % (pkg, help_code, _tail(help_output, 1200))
            )
        elif "usage" not in help_output.lower():
            problems.append("`python -m %s --help` did not print a usage line" % pkg)
    return tests, problems


def repair_prompt(errors: List[str]) -> str:
    lines = ["The project you returned was rejected for these reasons:", ""]
    lines += ["- %s" % error for error in errors]
    lines += [
        "",
        "Fix every problem so that `python -m unittest discover -s tests -t .` and `python -m <package> --help` "
        "both succeed from the project directory. The tests and the implementation must agree; do not leave any "
        "failing, skipped or erroring test. Return the complete corrected JSON object (same schema, no fences), "
        "keeping it under about 10000 characters.",
    ]
    return "\n".join(lines)


def generate_project(existing: List[dict], rounds: List[dict]) -> Tuple[dict, Path, int]:
    date_str = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    brief = pick_brief(existing)
    if brief:
        print("Brief: %s (%s)" % (brief["slug"], brief["title"]), flush=True)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(existing, date_str, brief)},
    ]
    existing_slugs = {item.get("slug", "") for item in existing}
    last_errors: List[str] = []
    for round_no in range(1, MAX_ROUNDS + 1):
        print("Generation round %d/%d (model %s)" % (round_no, MAX_ROUNDS, MODEL), flush=True)
        try:
            content = chat(messages)
        except TruncatedOutput as exc:
            errors = [str(exc)]
            last_errors = errors
            rounds.append({"round": round_no, "status": "rejected", "errors": errors})
            print("  round %d rejected: %s" % (round_no, errors[0]), flush=True)
            if round_no < MAX_ROUNDS:
                messages.append({
                    "role": "user",
                    "content": "Your previous answer was cut off at the output token limit. Return a much more compact "
                               "but complete project (same JSON schema, fewer lines of code and README) as strict JSON only.",
                })
            continue
        spec: object = None
        try:
            spec = extract_json(content)
            errors = validate_spec(spec, existing_slugs)
        except ValueError as exc:
            errors = [str(exc)]
        tests = 0
        if not errors and isinstance(spec, dict):
            project_dir = write_project(spec)
            tests, errors = run_project_checks(project_dir, spec["slug"])
            if not errors:
                rounds.append({"round": round_no, "tests": tests, "status": "passed"})
                return spec, project_dir, tests
            shutil.rmtree(project_dir, ignore_errors=True)
        last_errors = errors
        rounds.append({"round": round_no, "status": "rejected", "errors": errors})
        print("  round %d rejected: %s" % (round_no, _tail("; ".join(errors), 700).replace("\n", " | ")), flush=True)
        if round_no < MAX_ROUNDS:
            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "user", "content": repair_prompt(errors)})
    raise ForgeError("could not produce a valid project after %d rounds: %s" % (MAX_ROUNDS, "; ".join(last_errors[:3])))


# --------------------------------------------------------------------------- #
# Index, git and report
# --------------------------------------------------------------------------- #


def render_index(projects: List[dict]) -> str:
    lines = [README_START, "", "| Project | Pitch | Added |", "|---|---|---|"]
    for item in sorted(projects, key=lambda x: (x.get("created_at", ""), x.get("slug", ""))):
        title = str(item.get("title", item.get("slug", ""))).replace("|", "\\|")
        tagline = str(item.get("tagline", "")).replace("|", "\\|")
        added = str(item.get("created_at", ""))[:10]
        lines.append("| [%s](projects/%s/) | %s | %s |" % (title, item.get("slug", ""), tagline, added))
    lines += ["", README_END]
    return "\n".join(lines)


def update_readme() -> None:
    block = render_index(load_projects())
    if README_PATH.exists():
        text = README_PATH.read_text(encoding="utf-8")
    else:
        text = "# autoforge\n"
    if README_START in text and README_END in text:
        before = text.split(README_START, 1)[0]
        after = text.split(README_END, 1)[1]
        text = before + block + after
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    README_PATH.write_text(text, encoding="utf-8", newline="\n")


def _git(args: List[str], check: bool = True) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and proc.returncode != 0:
        raise ForgeError("git %s failed: %s" % (args[0], _redact(_tail(proc.stderr or proc.stdout, 600))))
    return (proc.stdout or "").strip()


def commit_and_push(slug: str, tagline: str) -> str:
    token = os.environ.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not token or not repo:
        raise ForgeError("GITHUB_TOKEN and GITHUB_REPOSITORY are required to publish")
    _git(["config", "user.name", "github-actions[bot]"])
    _git(["config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"])
    _git(["add", "projects", "README.md"])
    if not _git(["diff", "--cached", "--name-only"]):
        raise ForgeError("nothing to commit after generating the project")
    _git(["commit", "-m", "feat(forge): add %s — %s" % (slug, tagline)])
    _git(["pull", "--rebase", "origin", "HEAD"], check=False)
    remote = "https://x-access-token:%s@github.com/%s.git" % (token, repo)
    _git(["push", remote, "HEAD:main"])
    return _git(["rev-parse", "HEAD"])


def _run_url() -> str:
    server = os.environ.get("GITHUB_SERVER_URL") or "https://github.com"
    repo = os.environ.get("GITHUB_REPOSITORY") or ""
    run_id = os.environ.get("GITHUB_RUN_ID") or ""
    if repo and run_id:
        return "%s/%s/actions/runs/%s" % (server, repo, run_id)
    return ""


def render_markdown(report: dict) -> str:
    project = report.get("project") or {}
    lines: List[str] = []
    if report.get("status") == "passed":
        lines.append("# autoforge run: passed")
    else:
        lines.append("# autoforge run: failed")
    lines.append("")
    lines.append("- Generated: %s" % report.get("generated_at", ""))
    lines.append("- Model: `%s`" % report.get("model", ""))
    if report.get("run_url"):
        lines.append("- Workflow run: %s" % report["run_url"])
    if report.get("commit"):
        lines.append("- Commit: `%s`" % report["commit"])
    if project:
        lines += [
            "",
            "## New project: %s (`%s`)" % (project.get("title", ""), project.get("slug", "")),
            "",
            "> %s" % project.get("tagline", ""),
            "",
            project.get("description", ""),
            "",
            "- Unit tests passed: %s" % project.get("tests", 0),
            "- Files published: %s" % project.get("file_count", 0),
            "- Topics: %s" % ", ".join(project.get("topics", [])),
            "",
            "| File | Bytes |",
            "|---|---|",
        ]
        for name, size in project.get("file_sizes", {}).items():
            lines.append("| `%s` | %d |" % (name, size))
    if report.get("rounds"):
        lines += ["", "## Generation rounds", ""]
        for item in report["rounds"]:
            if item.get("status") == "passed":
                lines.append("- Round %d: passed (%d unit tests)" % (item["round"], item.get("tests", 0)))
            else:
                first = (item.get("errors") or ["unknown error"])[0].splitlines()[0]
                lines.append("- Round %d: rejected — %s" % (item["round"], first[:200]))
    if report.get("error"):
        lines += ["", "## Error", "", "```", str(report["error"])[:3000], "```"]
    return "\n".join(lines) + "\n"


def write_report(report: dict, report_dir: str) -> None:
    if not report_dir:
        return
    directory = Path(report_dir)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    (directory / "report.md").write_text(render_markdown(report), encoding="utf-8", newline="\n")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Forge and publish one new AI-generated project")
    parser.add_argument("--report-dir", default="")
    args = parser.parse_args(argv)

    started = _utc_now()
    report: dict = {
        "schema": 1,
        "generated_at": started,
        "status": "failed",
        "model": MODEL,
        "run_url": _run_url(),
        "commit": None,
        "project": None,
        "rounds": [],
        "error": None,
    }
    project_dir: Optional[Path] = None
    committed = False
    rounds: List[dict] = []
    report["rounds"] = rounds
    rc = 1
    try:
        existing = load_projects()
        spec, project_dir, tests = generate_project(existing, rounds)
        clean_caches(project_dir)
        write_meta(spec, tests, started)
        update_readme()
        file_sizes = {
            str(path.relative_to(project_dir)).replace("\\", "/"): path.stat().st_size
            for path in sorted(project_dir.rglob("*"))
            if path.is_file()
        }
        project = {
            "slug": spec["slug"],
            "title": spec["title"],
            "tagline": spec["tagline"],
            "description": spec["description"],
            "topics": spec["topics"],
            "tests": tests,
            "file_count": len(file_sizes),
            "file_sizes": file_sizes,
        }
        commit = commit_and_push(spec["slug"], spec["tagline"])
        committed = True
        report.update(status="passed", project=project, commit=commit)
        print("[PASS] forged %s (%s) with %d passing unit tests; commit %s" % (spec["slug"], spec["title"], tests, commit[:7]))
        rc = 0
    except Exception as exc:  # noqa: BLE001 - every failure must end up in the report
        message = _redact(str(exc)) or type(exc).__name__
        report["error"] = message
        print("[FAIL] %s" % message)
    finally:
        if project_dir is not None and not committed:
            shutil.rmtree(project_dir, ignore_errors=True)
            _git(["checkout", "--", "README.md"], check=False)

    write_report(report, args.report_dir)
    return rc


if __name__ == "__main__":
    sys.exit(main())
