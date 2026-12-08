#!/usr/bin/env python3
"""Build the Antigravity (`agy`) plugin for `agy plugin install`.

`agy plugin install` copies a plugin into `~/.gemini/config/plugins/<name>` and
refuses a symlink that leaves the plugin folder, so the shared
`plugin/skills/agent-registry` skill is copied into the staged tree. Hook
commands carry the absolute `registry-hook` path because the installed copy no
longer sits next to this repo.

  build.py stage <source-dir> <dest-dir> <registry-hook> <shared-skill-dir>
  build.py unglobal <global-hooks.json> [--dry-run]

`unglobal` removes only the managed `agent-registry` named hook from
`~/.gemini/config/hooks.json`; other named hooks (impeccable, …) stay.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

PLACEHOLDER = "__REGISTRY_HOOK__"
MANAGED = "agent-registry"


def load(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path: str | Path, data: dict) -> None:
    Path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def render_hooks(hooks: dict, hook: str) -> dict:
    """Return hooks with every placeholder replaced by the absolute hook path."""
    out = json.loads(json.dumps(hooks))
    for events in out.values():
        for handlers in events.values():
            for handler in handlers:
                command = str(handler.get("command") or "")
                handler["command"] = command.replace(PLACEHOLDER, str(hook))
    return out


def strip_managed(hooks: dict) -> dict:
    """Return the global hooks without the named hook this plugin now owns."""
    return {name: block for name, block in hooks.items() if name != MANAGED}


def stage(source: str | Path, dest: str | Path, hook: str, shared_skill: str | Path) -> None:
    """Copy the source plugin into dest, render hook commands, refresh the skill."""
    source, dest = Path(source), Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest)
    save(dest / "hooks.json", render_hooks(load(dest / "hooks.json"), hook))
    # The copy inside the plugin is what a plain `agy plugin install` uses; keep
    # it in step with the shared skill at install time so it cannot drift there.
    target = dest / "skills" / MANAGED
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(Path(shared_skill), target)


def main(argv: list[str]) -> int:
    if len(argv) >= 4 and argv[0] == "stage":
        stage(argv[1], argv[2], argv[3], argv[4])
        return 0
    if len(argv) >= 2 and argv[0] == "unglobal":
        path = Path(argv[1])
        if not path.exists():
            print(f"antigravity: no global hooks at {path}")
            return 0
        data = load(path)
        cleaned = strip_managed(data)
        if cleaned == data:
            print(f"antigravity: no managed hook in {path}")
            return 0
        if "--dry-run" in argv:
            print(f"antigravity: would remove {MANAGED} from {path}")
            return 0
        save(path, cleaned)
        print(f"antigravity: removed {MANAGED} from {path}")
        return 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
