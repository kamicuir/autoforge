#!/usr/bin/env python3
"""Forge one new project with an LLM, verify it, and publish it.

The project is built in several small model calls so that each response stays
short and reliable: metadata, core module, CLI entry point, tests and README.
Every generated file is validated, the generated unit tests and a CLI smoke
test are executed, and failing files are sent back to the model for repair
(up to three repair rounds) before anything is committed and pushed.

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

TOPIC_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,24}$")
MAX_FILE_BYTES = 60_000
MAX_ROUNDS = 3
MIN_TESTS = 3
DEFAULT_TIMEOUT = 200.0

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

META_SYSTEM = "You are a concise technical writer. Reply with a single strict JSON object and nothing else."
CODE_SYSTEM = (
    "You are a precise Python engineer. Output ONLY the complete content of the single file requested: "
    "raw file text, no markdown fences, no commentary. Use Python 3.9+ standard library only; "
    "the code must be deterministic, complete and runnable."
)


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


def chat(messages: List[dict], max_tokens: int = 3500, temperature: float = 0.4,
         timeout: float = DEFAULT_TIMEOUT, attempts: int = 2) -> str:
    """Call the chat completions endpoint (streaming) and return the content."""
    if not API_KEY:
        raise ForgeError("BEICHEN_API_KEY is not configured")
    payload = {
        "model": MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": True,
        # Ask the endpoint to answer without a long reasoning phase.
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
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            last_error = "HTTP %s: %s" % (exc.code, _tail(detail, 400))
            if exc.code not in (408, 409, 429) and exc.code < 500:
                raise ForgeError("model request failed (%s)" % last_error)
            if attempt < attempts:
                time.sleep(4 * attempt)
            continue
        except (TimeoutError, OSError) as exc:
            last_error = "%s: %s" % (type(exc).__name__, exc)
            if attempt < attempts:
                time.sleep(4 * attempt)
            continue
        content = "".join(chunks)
        elapsed = time.time() - started
        print("  model response: %d chars in %.1fs (finish_reason=%s, attempt %d)"
              % (len(content), elapsed, finish_reason, attempt), flush=True)
        if finish_reason == "length":
            raise TruncatedOutput("model output hit the token limit (finish_reason=length)", content)
        if not content.strip():
            raise ForgeError("model returned empty content (finish_reason=%s)" % finish_reason)
        return content
    raise ForgeError("model request failed after %d attempts (%s)" % (attempts, _redact(last_error)))


# --------------------------------------------------------------------------- #
# Text helpers
# --------------------------------------------------------------------------- #


def strip_fences(text: str) -> str:
    """Return the contents of the first fenced block, or the stripped text."""
    stripped = text.strip()
    if "```" in stripped:
        lines = stripped.splitlines()
        start = None
        for index, line in enumerate(lines):
            if line.strip().startswith("```"):
                if start is None:
                    start = index + 1
                else:
                    return "\n".join(lines[start:index]).strip() + "\n"
        if start is not None:
            return "\n".join(lines[start:]).strip() + "\n"
    return stripped + "\n"


def unwrap_fence(text: str) -> str:
    """Remove a code fence only when it wraps the entire response."""
    stripped = text.strip()
    lines = stripped.splitlines()
    if len(lines) >= 2 and lines[0].strip().startswith("```") and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1]).strip() + "\n"
    return stripped + "\n"


def compile_error(path: str, content: str) -> Optional[str]:
    try:
        compile(content, path, "exec")
    except SyntaxError as exc:
        return "%s: line %s: %s" % (type(exc).__name__, exc.lineno, exc.msg)
    return None


# --------------------------------------------------------------------------- #
# Generation
# --------------------------------------------------------------------------- #


def pick_brief(existing: List[dict]) -> Optional[dict]:
    used = {item.get("slug") for item in existing}
    for brief in BRIEFS:
        if brief["slug"] not in used:
            return brief
    return None


def validate_meta(meta: object) -> List[str]:
    errors: List[str] = []
    if not isinstance(meta, dict):
        return ["metadata is not a JSON object"]
    for field, lo, hi in (("title", 3, 80), ("tagline", 10, 140), ("description", 20, 500)):
        value = meta.get(field)
        if not isinstance(value, str) or not (lo <= len(value.strip()) <= hi):
            errors.append("%s must be a string of %d-%d characters" % (field, lo, hi))
    topics = meta.get("topics")
    if not isinstance(topics, list) or not (1 <= len(topics) <= 8):
        errors.append("topics must be a list of 1-8 lowercase tags")
    else:
        for topic in topics:
            if not isinstance(topic, str) or not TOPIC_RE.match(topic):
                errors.append("invalid topic %r" % (topic,))
                break
    return errors


def generate_meta(brief: dict) -> dict:
    prompt = (
        "Project slug: %s\nTitle hint: %s\nBrief: %s\n\n"
        "Return a JSON object with keys: title (2-5 words), tagline (one sentence, at most 110 characters), "
        "description (two sentences about what it does and who it is for), topics (3-5 lowercase tags). "
        "Output only the JSON object." % (brief["slug"], brief["title"], brief["brief"])
    )
    messages = [{"role": "system", "content": META_SYSTEM}, {"role": "user", "content": prompt}]
    last_errors: List[str] = []
    for _ in range(3):
        content = chat(messages, max_tokens=600, temperature=0.5)
        try:
            meta = json.loads(strip_fences(content))
        except ValueError as exc:
            last_errors = ["invalid JSON: %s" % exc]
        else:
            last_errors = validate_meta(meta)
            if not last_errors:
                meta["title"] = meta["title"].strip()
                meta["tagline"] = meta["tagline"].strip()
                meta["description"] = meta["description"].strip()
                meta["topics"] = [t.strip() for t in meta["topics"]]
                return meta
        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content": "Fix these problems and return the JSON object again: " + "; ".join(last_errors)})
    raise ForgeError("could not generate valid project metadata: %s" % "; ".join(last_errors))


def request_file(path: str, prompt: str, max_tokens: int = 3500, language: str = "python") -> str:
    """Ask the model for one file, verify it compiles, and retry on failure."""
    messages = [{"role": "system", "content": CODE_SYSTEM}, {"role": "user", "content": prompt}]
    problem = ""
    for _ in range(3):
        content = chat(messages, max_tokens=max_tokens)
        text = strip_fences(content)
        if len(text.encode("utf-8")) > MAX_FILE_BYTES:
            problem = "the file is too large; keep it concise"
        elif language == "python" and compile_error(path, text):
            problem = "the code does not compile: %s" % compile_error(path, text)
        else:
            return text
        print("  %s rejected: %s" % (path, problem), flush=True)
        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content": "The file %s was rejected: %s. Output the complete corrected file only." % (path, problem)})
    raise ForgeError("could not produce a valid %s (%s)" % (path, problem))


def brief_header(brief: dict, meta: dict) -> str:
    return "Project: %s (`%s`)\nBrief: %s" % (meta["title"], brief["slug"], brief["brief"])


def generate_project_files(brief: dict, meta: dict) -> Dict[str, str]:
    slug = brief["slug"]
    pkg = slug.replace("-", "_")
    header = brief_header(brief, meta)

    print("Writing %s/core.py" % pkg, flush=True)
    core = request_file(
        "%s/core.py" % pkg,
        header + "\n\nWrite the file `%s/core.py` (about 60-100 lines).\n"
        "- Implement the core logic of the brief as clean functions and, if useful, dataclasses, with type hints and docstrings.\n"
        "- Do not include argparse or an `if __name__ == \"__main__\"` block in this file.\n"
        "- Keep a clear public API that the CLI and the tests can import.\n"
        "Output only the Python code." % pkg,
        max_tokens=3500,
    )

    print("Writing %s/__main__.py" % pkg, flush=True)
    main = request_file(
        "%s/__main__.py" % pkg,
        header + "\n\nHere is `%s/core.py`:\n```python\n%s\n```\n\n"
        "Write the file `%s/__main__.py` (about 40-70 lines).\n"
        "- Build an argparse CLI that implements the brief on top of core.py, using relative imports (`from .core import ...`).\n"
        "- Provide a useful `--help` and clear error messages; exit 0 on success and non-zero on errors.\n"
        "- End with `if __name__ == \"__main__\": raise SystemExit(main())`.\n"
        "Output only the Python code." % (pkg, core, pkg),
        max_tokens=3000,
    )

    print("Writing tests/test_%s.py" % pkg, flush=True)
    tests = request_file(
        "tests/test_%s.py" % pkg,
        header + "\n\nHere is `%s/core.py`:\n```python\n%s\n```\n\nHere is `%s/__main__.py`:\n```python\n%s\n```\n\n"
        "Write the file `tests/test_%s.py` (about 60-100 lines) using unittest with 6-9 test methods.\n"
        "- Import the code with `from %s import core` and/or run the CLI with "
        "`subprocess.run([sys.executable, \"-m\", \"%s\", ...], cwd=PROJECT_ROOT)` where PROJECT_ROOT is the parent of the tests directory.\n"
        "- Test the public functions and CLI behaviour described in the brief, including error cases.\n"
        "- Assert ONLY behaviour that the implementation above really produces; trace every assertion carefully.\n"
        "- Deterministic: no network, no dependence on the current clock, timezone or locale; write files only inside tempfile directories.\n"
        "- The tests must pass with `python -m unittest discover -s tests -t .` from the project root.\n"
        "Output only the Python code." % (pkg, core, pkg, main, pkg, pkg, pkg),
        max_tokens=3500,
    )
    return {
        "%s/__init__.py" % pkg: '"""%s - %s"""\n\n__version__ = "0.1.0"\n' % (meta["title"], meta["tagline"]),
        "%s/core.py" % pkg: core,
        "%s/__main__.py" % pkg: main,
        "tests/__init__.py": "",
        "tests/test_%s.py" % pkg: tests,
    }


def write_readme(brief: dict, meta: dict, help_output: str) -> str:
    header = brief_header(brief, meta)
    return unwrap_fence(chat(
        [
            {"role": "system", "content": CODE_SYSTEM},
            {
                "role": "user",
                "content": header + "\n\nReal `--help` output of the CLI:\n```text\n" + help_output.strip() + "\n```\n\n"
                "Write `README.md` (30-45 lines of markdown):\n"
                "- Start with `# %s` and a one-line pitch.\n"
                "- Sections: Why it exists, Features, Quick start, How it works, Tests, License (MIT).\n"
                "- In Quick start show short example commands and their exact output; only show output you are certain the "
                "code produces (the help output above is real).\n"
                "- No external images and no links to files that do not exist.\n"
                "Output only the markdown." % meta["title"],
            },
        ],
        max_tokens=2500,
    )).strip() + "\n"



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


def write_project(project_dir: Path, files: Dict[str, str]) -> None:
    if project_dir.exists():
        raise ForgeError("project directory already exists: %s" % project_dir)
    project_dir.mkdir(parents=True)
    for name, content in files.items():
        target = project_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")


def write_meta(spec: dict, tests: int, created_at: str, project_dir: Path) -> None:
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
# Verification and repair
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


def run_project_checks(project_dir: Path, slug: str) -> Tuple[int, List[str], str]:
    pkg = slug.replace("-", "_")
    problems: List[str] = []
    code, output = _run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-v"],
        project_dir,
        180,
    )
    match = re.search(r"Ran (\d+) tests?", output)
    tests = int(match.group(1)) if match else 0
    help_output = ""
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
    return tests, problems, help_output


def repair_project(project_dir: Path, brief: dict, meta: dict, problems: List[str]) -> bool:
    """Ask the model to fix the single file that causes the failure."""
    slug = brief["slug"]
    pkg = slug.replace("-", "_")
    editable = ["%s/core.py" % pkg, "%s/__main__.py" % pkg, "tests/test_%s.py" % pkg]
    sources = []
    for name in editable:
        path = project_dir / name
        if path.exists():
            sources.append("### %s\n```python\n%s\n```" % (name, path.read_text(encoding="utf-8")))
    prompt = (
        brief_header(brief, meta) + "\n\nCurrent files:\n\n" + "\n\n".join(sources) + "\n\n"
        "The project fails verification:\n" + _tail("\n".join(problems), 2500) + "\n\n"
        "Choose the ONE file that must change to fix this and reply in exactly this format:\n"
        "FILE: <relative path, one of: %s>\n"
        "<the complete corrected content of that file>\n\n"
        "The corrected project must pass `python -m unittest discover -s tests -t .` and "
        "`python -m %s --help` from the project root. Tests and implementation must agree; do not leave any "
        "failing or skipped test. Output nothing else." % (", ".join(editable), pkg)
    )
    try:
        content = chat(
            [{"role": "system", "content": CODE_SYSTEM}, {"role": "user", "content": prompt}],
            max_tokens=8000,
        )
    except TruncatedOutput as exc:
        print("  repair reply was truncated (%s); will retry" % exc, flush=True)
        return False
    match = re.search(r"FILE:\s*([A-Za-z0-9_./-]+)", content)
    if not match:
        print("  repair reply did not name a file", flush=True)
        return False
    name = match.group(1).strip()
    if name not in editable:
        print("  repair reply named an unexpected file: %s" % name, flush=True)
        return False
    body = content[match.end():].lstrip("\r\n")
    text = strip_fences(body)
    error = compile_error(name, text)
    if error:
        print("  repair file %s does not compile: %s" % (name, error), flush=True)
        return False
    if len(text.encode("utf-8")) > MAX_FILE_BYTES:
        print("  repair file %s is too large" % name, flush=True)
        return False
    (project_dir / name).write_text(text, encoding="utf-8", newline="\n")
    print("  repaired %s (%d chars)" % (name, len(text)), flush=True)
    return True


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
    lines.append("# autoforge run: %s" % ("passed" if report.get("status") == "passed" else "failed"))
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


# --------------------------------------------------------------------------- #
# Main flow
# --------------------------------------------------------------------------- #


def build_project(brief: dict, project_dir: Path) -> Tuple[dict, int, str]:
    meta = generate_meta(brief)
    print("Metadata: %s — %s" % (meta["title"], meta["tagline"]), flush=True)
    files = generate_project_files(brief, meta)
    files["LICENSE"] = LICENSE_TEXT
    write_project(project_dir, files)

    tests, problems, help_output = run_project_checks(project_dir, brief["slug"])
    repair_round = 0
    while problems and repair_round < MAX_ROUNDS:
        repair_round += 1
        print("Repair round %d/%d: %s" % (repair_round, MAX_ROUNDS, _tail(problems[0], 160).replace("\n", " | ")), flush=True)
        if not repair_project(project_dir, brief, meta, problems):
            continue
        tests, problems, help_output = run_project_checks(project_dir, brief["slug"])
    if problems:
        raise ForgeError("project failed verification after %d repair rounds: %s" % (MAX_ROUNDS, _tail(problems[0], 1200)))

    readme = write_readme(brief, meta, help_output)
    (project_dir / "README.md").write_text(readme, encoding="utf-8", newline="\n")
    return meta, tests, help_output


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
        "error": None,
    }
    project_dir: Optional[Path] = None
    committed = False
    rc = 1
    try:
        existing = load_projects()
        brief = pick_brief(existing)
        if brief is None:
            raise ForgeError("all curated project briefs are already published; add new briefs to scripts/forge.py")
        print("Brief: %s (%s)" % (brief["slug"], brief["title"]), flush=True)
        project_dir = PROJECTS_DIR / brief["slug"]
        meta, tests, _ = build_project(brief, project_dir)
        clean_caches(project_dir)
        spec = {
            "slug": brief["slug"],
            "title": meta["title"],
            "tagline": meta["tagline"],
            "description": meta["description"],
            "topics": meta["topics"],
        }
        write_meta(spec, tests, started, project_dir)
        update_readme()
        file_sizes = {
            str(path.relative_to(project_dir)).replace("\\", "/"): path.stat().st_size
            for path in sorted(project_dir.rglob("*"))
            if path.is_file()
        }
        project = {
            "slug": brief["slug"],
            "title": meta["title"],
            "tagline": meta["tagline"],
            "description": meta["description"],
            "topics": meta["topics"],
            "tests": tests,
            "file_count": len(file_sizes),
            "file_sizes": file_sizes,
        }
        commit = commit_and_push(brief["slug"], meta["tagline"])
        committed = True
        report.update(status="passed", project=project, commit=commit)
        print("[PASS] forged %s (%s) with %d passing unit tests; commit %s"
              % (brief["slug"], meta["title"], tests, commit[:7]), flush=True)
        rc = 0
    except Exception as exc:  # noqa: BLE001 - every failure must end up in the report
        message = _redact(str(exc)) or type(exc).__name__
        report["error"] = message
        print("[FAIL] %s" % message, flush=True)
    finally:
        if project_dir is not None and not committed:
            shutil.rmtree(project_dir, ignore_errors=True)
            _git(["checkout", "--", "README.md"], check=False)

    write_report(report, args.report_dir)
    return rc


if __name__ == "__main__":
    sys.exit(main())
