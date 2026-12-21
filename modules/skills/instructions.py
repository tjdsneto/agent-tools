#!/usr/bin/env python3
"""agt instructions: link each enabled harness's global instruction file to the user's copy.

The destination comes from manifest.toml `[harness.X].instruction`; the source from the user
config's `[instructions]`. A harness with no entry is left alone. A real file in the way is
copied to `<dest>.backup` once, then replaced by the link; nothing else is ever overwritten.
"""

import sys

if sys.version_info < (3, 11):
    sys.exit("agent-tools needs Python 3.11+; install it with: brew install python")

import os
import shutil
import tomllib
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from lib import user_config  # noqa: E402


class Action(NamedTuple):
    kind: str  # create | noop | backup | skip
    harness: str
    dest: Path | None
    source: Path
    reason: str


def _points_at(dest: Path, target: Path) -> bool:
    """dest is a symlink naming target (resolved, so a relative link counts)."""
    try:
        text = os.readlink(dest)
    except OSError:
        return False
    pointed = Path(text) if os.path.isabs(text) else dest.parent / text
    return os.path.realpath(pointed) == os.path.realpath(target)


def _backup_path(dest: Path) -> Path:
    return dest.with_name(dest.name + ".backup")


def plan(manifest: dict, cfg: dict | None, config_file: Path, home: Path) -> list[Action]:
    enabled = user_config.enabled_harnesses(manifest, cfg, home)
    catalog = manifest.get("harness", {})
    actions: list[Action] = []
    for harness, source in user_config.instruction_files(cfg, config_file).items():
        value = catalog.get(harness, {}).get("instruction")
        dest = user_config._expand_home(value, home) if value else None
        if dest is None:
            actions.append(Action("skip", harness, None, source, "the manifest names no instruction file"))
        elif harness not in enabled:
            actions.append(Action("skip", harness, dest, source, "harness not enabled"))
        elif not source.is_file():
            actions.append(Action("skip", harness, dest, source, "source not found"))
        elif not os.path.lexists(dest):
            actions.append(Action("create", harness, dest, source, "new"))
        elif dest.is_symlink():
            if _points_at(dest, source):
                actions.append(Action("noop", harness, dest, source, "linked"))
            else:
                actions.append(Action("skip", harness, dest, source, f"symlink to {os.readlink(dest)}"))
        elif not dest.is_file():
            actions.append(Action("skip", harness, dest, source, "a real directory is in the way"))
        elif os.path.lexists(_backup_path(dest)):
            actions.append(Action("skip", harness, dest, source,
                                  f"a real file, and {_backup_path(dest).name} already exists"))
        else:
            actions.append(Action("backup", harness, dest, source, f"real file kept as {_backup_path(dest).name}"))
    return actions


def _link(dest: Path, source: Path) -> None:
    """Put the link at dest in one rename, so dest is never missing."""
    temp = dest.parent / f".{dest.name}.agt-instructions-{os.getpid()}"
    if os.path.lexists(temp):
        os.unlink(temp)
    os.symlink(source, temp)
    os.replace(temp, dest)


def apply(actions: list[Action]) -> int:
    """Make the planned changes; return how many failed (each is printed)."""
    failed = 0
    for action in actions:
        try:
            if action.kind == "create":
                action.dest.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(action.source, action.dest)
            elif action.kind == "backup":
                backup = _backup_path(action.dest)
                # Re-check right before: a backup that appeared since the plan is never overwritten.
                if os.path.lexists(backup) or action.dest.is_symlink() or not action.dest.is_file():
                    raise OSError("changed since the plan; left as it is")
                shutil.copy2(action.dest, backup)
                _link(action.dest, action.source)
        except OSError as exc:
            failed += 1
            print(f"agt instructions: {action.kind} {action.dest}: {exc}", file=sys.stderr)
    return failed


def _line(action: Action) -> str:
    dest = action.dest if action.dest is not None else "-"
    return f"{action.kind:<8} {action.harness:<10} {dest} -> {action.source}  ({action.reason})"


USAGE = "usage: agt instructions install [--dry-run]"


def main(argv: list[str], root: Path | None = None) -> int:
    root = root or ROOT
    command, flags = (argv[0] if argv else ""), set(argv[1:])
    if command in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    if command != "install" or flags - {"--dry-run"}:
        print(USAGE, file=sys.stderr)
        return 2
    home = Path.home()
    try:
        with (root / "manifest.toml").open("rb") as file:
            manifest = tomllib.load(file)
        config_file = user_config.config_path(home=home)
        cfg = user_config.load(config_file)
        if cfg is None:
            print(f"agt instructions: no config at {config_file}; nothing to link", file=sys.stderr)
            return 0
        errors, _ = user_config.validate(manifest, cfg, config_file, home)
        if errors:
            for error in errors:
                print(f"agt instructions: {config_file}: {error}", file=sys.stderr)
            return 1
        actions = plan(manifest, cfg, config_file, home)
    except (user_config.ConfigError, OSError, ValueError) as exc:
        print(f"agt instructions: {exc}", file=sys.stderr)
        return 1
    for action in actions:
        print(_line(action))
    if "--dry-run" not in flags and apply(actions):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
