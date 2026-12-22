"""Installed skill names: a source's prefix joined to the skill's name, and the SKILL.md rewrite
that gives a generated folder that name."""

from __future__ import annotations

import re

PREFIX_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_NAME_LINE = re.compile(r"^name:(\s*)(.*?)(\s*)$")


def valid_prefix(value) -> bool:
    return isinstance(value, str) and PREFIX_RE.match(value) is not None


def installed_name(name: str, prefix: str | None, separator: str = ":") -> str:
    return f"{prefix}{separator}{name}" if prefix else name


def _split(line: str) -> tuple[str, str]:
    content = line.rstrip("\r\n")
    return content, line[len(content):]


def rewrite_name(text: str, new_name: str) -> str | None:
    """text with the top-level name: value of its leading --- frontmatter set to new_name.

    Every other byte is kept, the line ending and quote style of the name line included.
    None when there is no closed frontmatter block or it has no top-level name: key."""
    lines = text.splitlines(keepends=True)
    if not lines or _split(lines[0])[0] != "---":
        return None
    for index in range(1, len(lines)):
        content, ending = _split(lines[index])
        if content == "---":
            return None
        match = _NAME_LINE.match(content)
        if match is None:
            continue
        before, value, after = match.groups()
        quote = value[0] if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0] else ""
        lines[index] = f"name:{before}{quote}{new_name}{quote}{after}{ending}"
        if not any(_split(line)[0] == "---" for line in lines[index + 1:]):
            return None
        return "".join(lines)
    return None
