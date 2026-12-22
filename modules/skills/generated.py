"""Generated skill folders, for harnesses that name a skill after its SKILL.md name: key.

A generated folder holds a copy of the source SKILL.md with the installed name, a symlink to
each other top-level entry of the source skill, and a marker naming the source it was built from.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Mapping
from pathlib import Path

from modules.skills import naming

MARKER = ".agt-source"


def generated_root(env: Mapping[str, str] = os.environ, home: Path | None = None) -> Path:
    state_home = env.get("XDG_STATE_HOME")
    root = Path(state_home) if state_home else (home or Path.home()) / ".local/state"
    return root / "agent-tools/generated-skills"


def entries(skill: Path) -> list[str]:
    """The source entries a generated folder links: every top-level name but SKILL.md and dotfiles."""
    return sorted(
        entry.name for entry in skill.iterdir()
        if entry.name != "SKILL.md" and not entry.name.startswith(".")
    )


def skill_md_hash(skill: Path) -> str:
    return hashlib.sha256((skill / "SKILL.md").read_bytes()).hexdigest()


def read_marker(folder: Path) -> dict | None:
    try:
        data = json.loads((folder / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def is_current(folder: Path, skill: Path) -> bool:
    """folder was built from skill's current SKILL.md and entry list."""
    marker = read_marker(folder)
    try:
        return (
            marker is not None
            and marker.get("source") == str(skill)
            and (folder / "SKILL.md").is_file()
            and marker.get("skill_md_sha256") == skill_md_hash(skill)
            and marker.get("entries") == entries(skill)
        )
    except OSError:
        return False


def build(skill: Path, folder: Path, name: str) -> None:
    """Build (or rebuild) folder from skill, under the installed name.

    ValueError when the source SKILL.md has no frontmatter name: to rewrite; OSError when
    something other than a generated folder is at folder."""
    text = (skill / "SKILL.md").read_bytes().decode("utf-8")
    rewritten = naming.rewrite_name(text, name)
    if rewritten is None:
        raise ValueError(f"{skill / 'SKILL.md'} has no frontmatter name: to rewrite")
    if os.path.lexists(folder) and (folder.is_symlink() or read_marker(folder) is None):
        raise OSError(f"{folder} is not a generated folder")
    folder.parent.mkdir(parents=True, exist_ok=True)
    temp = folder.parent / f".{folder.name}.agt-build-{os.getpid()}"
    old = folder.parent / f".{folder.name}.agt-old-{os.getpid()}"
    for leftover in (temp, old):
        if os.path.lexists(leftover):
            shutil.rmtree(leftover)
    try:
        temp.mkdir()
        (temp / "SKILL.md").write_bytes(rewritten.encode("utf-8"))
        linked = entries(skill)
        for entry in linked:
            os.symlink(skill / entry, temp / entry)
        marker = {"source": str(skill), "name": name, "skill_md_sha256": skill_md_hash(skill), "entries": linked}
        (temp / MARKER).write_text(json.dumps(marker, indent=2) + "\n", encoding="utf-8")
        if os.path.lexists(folder):
            os.replace(folder, old)
        os.replace(temp, folder)
    finally:
        for leftover in (temp, old):
            if os.path.lexists(leftover):
                shutil.rmtree(leftover)


def owns(folder: Path, root: Path | None = None) -> bool:
    """folder is a generated folder: a real folder with a marker, at <root>/<harness>/<name>.

    A marker alone is not enough: a folder copied out of the root (cp -R) carries one too."""
    root = generated_root() if root is None else root
    try:
        placed = Path(os.path.realpath(folder)).parent.parent == Path(os.path.realpath(root))
    except OSError:
        return False
    return placed and not folder.is_symlink() and read_marker(folder) is not None


def remove(folder: Path, root: Path | None = None) -> None:
    """Delete a generated folder; refuse anything else (see owns)."""
    if not owns(folder, root):
        raise OSError(f"{folder} is not a generated folder")
    shutil.rmtree(folder)
