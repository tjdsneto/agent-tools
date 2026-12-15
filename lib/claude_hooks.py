#!/usr/bin/env python3
"""Merge a module's Claude Code hooks into a user's settings.json.

  claude_hooks.py merge <settings.json> <template.json> <bin> --owned <suffix> [--owned <suffix> ...]

The template is a hooks file in Claude Code's shape (`{"hooks": {<event>: [<group>, ...]}}`)
whose commands start with the `__BIN__` placeholder; `<bin>` replaces it (shell-quoted).

A hook command is owned when its first word is, or ends with `/` plus, one of the `--owned`
suffixes. The merge removes every owned command from the existing hooks (a group left empty
goes too) and appends the template's groups per event. Everything else in the file keeps its
place: other hooks, other keys, the event order. Running it twice gives the same file.
The file is written in place, so a settings.json that is a symlink stays one.
"""
from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

PLACEHOLDER = "__BIN__"


def first_word(command: object) -> str:
    text = str(command or "")
    try:
        words = shlex.split(text)
    except ValueError:
        words = text.split()
    return words[0] if words else ""


def is_owned(command: object, owned: list[str]) -> bool:
    exe = first_word(command)
    return bool(exe) and any(exe == s or exe.endswith("/" + s) for s in owned)


def render(value, bin_path: str):
    if isinstance(value, dict):
        return {k: render(v, bin_path) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, bin_path) for v in value]
    if isinstance(value, str):
        return value.replace(PLACEHOLDER, shlex.quote(bin_path))
    return value


def merge(settings: dict, template: dict, bin_path: str, owned: list[str]) -> dict:
    current = settings.get("hooks")
    current = current if isinstance(current, dict) else {}
    hooks: dict = {}
    for event, groups in current.items():
        if not isinstance(groups, list):
            hooks[event] = groups
            continue
        kept = []
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                kept.append(group)
                continue
            items = [
                item for item in group["hooks"]
                if not (isinstance(item, dict) and is_owned(item.get("command"), owned))
            ]
            if items:
                kept.append({**group, "hooks": items})
        if kept or not groups:
            hooks[event] = kept
    for event, groups in (render(template.get("hooks") or {}, bin_path)).items():
        hooks.setdefault(event, [])
        if not isinstance(hooks[event], list):
            hooks[event] = []
        hooks[event].extend(groups)
    return {**settings, "hooks": hooks}


def main(argv: list[str]) -> int:
    if len(argv) < 4 or argv[0] != "merge":
        print(__doc__.strip(), file=sys.stderr)
        return 2
    settings_path, template_path, bin_path = Path(argv[1]), Path(argv[2]), argv[3]
    owned, rest = [], argv[4:]
    while rest:
        if rest[0] == "--owned" and len(rest) > 1:
            owned.append(rest[1])
            rest = rest[2:]
        else:
            print(f"claude_hooks: unexpected argument {rest[0]!r}", file=sys.stderr)
            return 2
    if not owned:
        print("claude_hooks: at least one --owned suffix is required", file=sys.stderr)
        return 2
    text = settings_path.read_text(encoding="utf-8") if settings_path.exists() else ""
    settings = json.loads(text) if text.strip() else {}
    if not isinstance(settings, dict):
        print(f"claude_hooks: {settings_path} is not a JSON object; left as is", file=sys.stderr)
        return 1
    template = json.loads(template_path.read_text(encoding="utf-8"))
    merged = merge(settings, template, bin_path, owned)
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
