"""Core logic for validating and normalizing INI-style configuration files."""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass
class Problem:
    """A single validation problem with its line number and message."""

    line: int
    message: str


@dataclass
class Section:
    """A parsed INI section with its name, line number, and key/value pairs."""

    name: str
    line: int
    entries: List[Tuple[str, str, int]]


def parse_ini(text: str) -> Tuple[List[Section], List[Problem]]:
    """Parse INI text into sections and report malformed lines.

    Returns a tuple of (sections, problems). Malformed lines are recorded as
    problems; valid sections and entries are still returned.
    """
    sections: List[Section] = []
    problems: List[Problem] = []
    current: Optional[Section] = None

    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip()
            if not name:
                problems.append(Problem(lineno, "empty section name"))
                current = None
                continue
            current = Section(name=name, line=lineno, entries=[])
            sections.append(current)
            continue
        if "=" in line:
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if not key:
                problems.append(Problem(lineno, "empty key"))
                continue
            if current is None:
                problems.append(Problem(lineno, "key outside of any section"))
                continue
            current.entries.append((key, value, lineno))
            continue
        problems.append(Problem(lineno, f"malformed line: {line!r}"))

    return sections, problems


def check_ini(text: str, required: Optional[List[str]] = None) -> List[Problem]:
    """Validate INI text and return all problems found.

    Detects malformed lines, duplicate sections, duplicate keys within a
    section, and missing required keys (given as ``section.key`` or ``key``).
    """
    sections, problems = parse_ini(text)
    seen_sections: Dict[str, int] = {}
    seen_keys: Dict[Tuple[str, str], int] = {}
    present: Dict[str, set] = {}

    for section in sections:
        if section.name in seen_sections:
            problems.append(
                Problem(
                    section.line,
                    f"duplicate section [{section.name}] "
                    f"(first at line {seen_sections[section.name]})",
                )
            )
        else:
            seen_sections[section.name] = section.line
        present.setdefault(section.name, set())
        for key, _value, lineno in section.entries:
            ident = (section.name, key)
            if ident in seen_keys:
                problems.append(
                    Problem(
                        lineno,
                        f"duplicate key {key!r} in [{section.name}] "
                        f"(first at line {seen_keys[ident]})",
                    )
                )
            else:
                seen_keys[ident] = lineno
            present[section.name].add(key)

    for req in required or []:
        if "." in req:
            sec_name, key_name = req.split(".", 1)
            if key_name not in present.get(sec_name, set()):
                problems.append(
                    Problem(0, f"missing required key {key_name!r} in [{sec_name}]")
                )
        else:
            if not any(req in keys for keys in present.values()):
                problems.append(Problem(0, f"missing required key {req!r}"))

    problems.sort(key=lambda p: (p.line, p.message))
    return problems


def normalize_ini(text: str) -> str:
    """Return a canonical form of the INI text.

    Whitespace is trimmed, keys are lowercased, duplicate keys keep their
    first value, and sections are separated by a single blank line.
    """
    sections, _problems = parse_ini(text)
    blocks: List[str] = []
    for section in sections:
        lines = [f"[{section.name}]"]
        seen: set = set()
        for key, value, _lineno in section.entries:
            lkey = key.lower()
            if lkey in seen:
                continue
            seen.add(lkey)
            lines.append(f"{lkey} = {value}" if value else lkey)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")
