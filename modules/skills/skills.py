#!/usr/bin/env python3
"""agt skills: link agent-tools' skills and the user's skill folders into each enabled harness.

Every link is a directory symlink <skill_root>/<name> -> <source>/<name>. Each link this
tool makes is recorded in a ledger; only ledger entries are ever retargeted or removed.
"""

import sys

if sys.version_info < (3, 11):
    sys.exit("agent-tools needs Python 3.11+; install it with: brew install python")

import json
import os
import tempfile
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from lib import user_config  # noqa: E402

AGENT_TOOLS = "agent-tools"
LEDGER_VERSION = 1


class Want(NamedTuple):
    name: str
    target: Path
    dest: Path
    harnesses: list[str]
    source: str


class Action(NamedTuple):
    kind: str  # create | noop | adopt | migrate | retarget | skip | remove
    dest: Path
    target: Path | None
    harnesses: list[str]
    source: str | None
    reason: str
    # migrate, and remove of a per-file folder: the skill folder its links point into.
    old: Path | None = None


def _accepts_user_sources(spec: dict) -> bool:
    # personal_skills is the key's old name; manifest.toml still uses it until the switch-over.
    return spec.get("user_sources", True) is not False and spec.get("personal_skills", True) is not False


def _skill_names(folder: Path) -> list[str]:
    """Skill folders in a source: <folder>/<name>/SKILL.md, name not starting with a dot."""
    return sorted(
        entry.name for entry in folder.iterdir()
        if not entry.name.startswith(".") and entry.is_dir() and (entry / "SKILL.md").is_file()
    )


def _raw_source_paths(cfg: dict | None) -> list[str]:
    return [str(entry.get("path")) for entry in (cfg or {}).get("skills", {}).get("source", [])]


def harness_roots(manifest: dict, cfg: dict | None, home: Path) -> dict[str, Path]:
    """Each enabled harness's skill root (Hermes only when it is installed)."""
    roots: dict[str, Path] = {}
    for harness in user_config.enabled_harnesses(manifest, cfg, home):
        skill_root = user_config.skill_root(manifest, cfg, harness, home)
        if skill_root is None:
            continue
        # Hermes is linked only when it is installed.
        if harness == "hermes" and not skill_root.is_dir():
            continue
        roots[harness] = skill_root
    return roots


def scan_roots(manifest: dict, cfg: dict | None, home: Path) -> dict[str, list[Path]]:
    """Per enabled harness, the folders to look in for old links: its skill root, then its
    catalog `legacy_skill_roots` (where an old linker put links this tool no longer makes)."""
    catalog = manifest.get("harness", {})
    found: dict[str, list[Path]] = {}
    for harness, skill_root in harness_roots(manifest, cfg, home).items():
        legacy = [user_config._expand_home(str(value), home)
                  for value in catalog.get(harness, {}).get("legacy_skill_roots", [])]
        found[harness] = [skill_root] + [path for path in legacy if path != skill_root]
    return found


def adopt_roots(cfg: dict | None, config_file: Path, root: Path) -> list[Path]:
    """Folders whose skills this tool links: a link into one of them counts as its own."""
    return [root / "skills"] + [source.path for source in user_config.sources(cfg, config_file)]


def collect(
    manifest: dict, cfg: dict | None, config_file: Path, root: Path, home: Path,
) -> tuple[list[Want], list[str]]:
    """What should be linked where, and warnings (missing sources, name collisions)."""
    warnings: list[str] = []
    enabled = user_config.enabled_harnesses(manifest, cfg, home)
    catalog = manifest.get("harness", {})
    roots = harness_roots(manifest, cfg, home)

    # Each provider: its label and folder, and for each skill name the harnesses that take it.
    providers: list[tuple[str, Path, dict[str, list[str]]]] = []
    skill_dir = root / "skills"
    engines_of = {name: spec.get("engines", []) for name, spec in manifest.get("skill", {}).items()}
    if skill_dir.is_dir():
        providers.append((AGENT_TOOLS, skill_dir, {
            name: list(engines_of.get(name, [])) for name in _skill_names(skill_dir)
        }))
    for raw, source in zip(_raw_source_paths(cfg), user_config.sources(cfg, config_file)):
        if not source.path.is_dir():
            problem = "is not a folder" if os.path.lexists(source.path) else "does not exist"
            warnings.append(f"skill source {raw} {problem} ({source.path}); skipped")
            continue
        if source.engines is None:
            harnesses = [h for h in enabled if _accepts_user_sources(catalog.get(h, {}))]
        else:
            harnesses = [h for h in enabled if h in source.engines]
        providers.append((raw, source.path, {name: harnesses for name in _skill_names(source.path)}))

    wants: dict[Path, Want] = {}
    for label, folder, skills in providers:
        for name, harnesses in skills.items():
            target = folder / name
            for harness in harnesses:
                if harness not in roots:
                    continue
                dest = roots[harness] / name
                held = wants.get(dest)
                if held is None:
                    wants[dest] = Want(name, target, dest, [harness], label)
                elif held.target == target:
                    if harness not in held.harnesses:
                        held.harnesses.append(harness)
                else:
                    message = f"skill {name}: {held.target} wins over {target} ({label}) at {dest}"
                    if message not in warnings:
                        warnings.append(message)
    return list(wants.values()), warnings


def _link_text(path: Path) -> str | None:
    try:
        return os.readlink(path)
    except OSError:
        return None


def _points_at(dest: Path, target: Path) -> bool:
    """dest is a symlink whose own text names target (resolved, so a relative link counts)."""
    text = _link_text(dest)
    if text is None:
        return False
    if text == str(target):
        return True
    pointed = Path(text) if os.path.isabs(text) else dest.parent / text
    return os.path.realpath(pointed) == os.path.realpath(target)


def _owned(ledger: dict) -> dict[str, dict]:
    return {entry["dest"]: entry for entry in ledger.get("links", [])}


def _pointed(link: Path) -> Path:
    """Where a symlink points, as an absolute path; folders on the way resolved, the last name kept."""
    text = os.readlink(link)
    pointed = Path(text) if os.path.isabs(text) else link.parent / text
    if pointed.name in ("", ".", ".."):
        return Path(os.path.realpath(pointed))
    return Path(os.path.realpath(pointed.parent)) / pointed.name


def _inside(path: Path, roots: list[Path]) -> tuple[Path, int] | None:
    """The skill folder (<root>/<name>) holding path, and path's depth below the root."""
    for root in roots:
        if path.is_relative_to(root):
            parts = path.relative_to(root).parts
            if parts and not parts[0].startswith("."):
                return root / parts[0], len(parts)
    return None


def _adoptable(link: Path, roots: list[Path]) -> Path | None:
    """The skill folder a symlink points at, when that folder is a skill of an adopt root."""
    found = _inside(_pointed(link), roots)
    return found[0] if found and found[1] == 1 else None


def _per_file(folder: Path, roots: list[Path]) -> tuple[str, Path | None]:
    """Sort a real folder: ("per-file", skill) when every entry is a symlink into one skill
    folder of an adopt root (an old linker's per-file install); ("mixed", None) when some entry
    links into an adopt root but not all fit; ("other", None) otherwise, an empty folder included."""
    entries = list(folder.iterdir())
    skills: set[Path] = set()
    fits = 0
    for entry in entries:
        found = _inside(_pointed(entry), roots) if entry.is_symlink() else None
        if found and found[1] >= 2:
            skills.add(found[0])
            fits += 1
    if not skills:
        return "other", None
    if fits == len(entries) and len(skills) == 1:
        return "per-file", skills.pop()
    return "mixed", None


def plan(
    wants: list[Want],
    ledger: dict,
    adopt_roots: list[Path] = (),
    scan_roots: dict[str, list[Path]] | None = None,
) -> list[Action]:
    """What to do at each destination.

    adopt_roots: folders whose links count as this tool's own (agent-tools' skills/ and every
    declared source). scan_roots: per enabled harness, the folders to look in for links an old
    linker left (its skill root, then its legacy roots).
    """
    owned = _owned(ledger)
    roots = [Path(os.path.realpath(root)) for root in adopt_roots]
    actions: list[Action] = []
    wanted = set()
    for want in wants:
        dest, key = want.dest, str(want.dest)
        wanted.add(key)
        harnesses = list(want.harnesses)
        if not os.path.lexists(dest):
            actions.append(Action("create", dest, want.target, harnesses, want.source, "new"))
        elif dest.is_symlink():
            if _points_at(dest, want.target):
                if key in owned:
                    actions.append(Action("noop", dest, want.target, harnesses, want.source, "linked"))
                else:
                    actions.append(Action("adopt", dest, want.target, harnesses, want.source,
                                          "already linked; recorded in the ledger"))
            elif key in owned and _points_at(dest, Path(owned[key]["target"])):
                actions.append(Action(
                    "retarget", dest, want.target, harnesses, want.source, f"was {_link_text(dest)}",
                ))
            elif key not in owned and _adoptable(dest, roots):
                actions.append(Action(
                    "retarget", dest, want.target, harnesses, want.source,
                    f"left by an old linker; was {_link_text(dest)}",
                ))
            else:
                actions.append(Action(
                    "skip", dest, want.target, harnesses, want.source,
                    f"symlink to {_link_text(dest)}, not made by agt skills"
                    if key not in owned else f"changed to {_link_text(dest)} since it was linked",
                ))
        else:
            shape, old = _per_file(dest, roots) if dest.is_dir() else ("other", None)
            if shape == "per-file":
                actions.append(Action(
                    "migrate", dest, want.target, harnesses, want.source,
                    f"per-file links into {old}", old,
                ))
            else:
                what = "directory" if dest.is_dir() else "file"
                actions.append(Action(
                    "skip", dest, want.target, harnesses, want.source, f"a real {what} is in the way",
                ))
    for key, entry in owned.items():
        if key in wanted:
            continue
        dest, target = Path(key), Path(entry["target"])
        harnesses = list(entry.get("harnesses", []))
        if not os.path.lexists(dest):
            actions.append(Action("skip", dest, target, harnesses, entry.get("source"),
                                  "already gone; dropped from the ledger"))
        elif dest.is_symlink() and _points_at(dest, target):
            actions.append(Action("remove", dest, target, harnesses, entry.get("source"), "no longer wanted"))
        else:
            actions.append(Action("skip", dest, target, harnesses, entry.get("source"),
                                  "changed since it was linked; dropped from the ledger"))
    # Links an old linker left in a scanned folder that nothing above has dealt with.
    found: dict[str, list[str]] = {}
    for harness, folders in (scan_roots or {}).items():
        for folder in folders:
            if not folder.is_dir():
                continue
            for entry in sorted(folder.iterdir()):
                key = str(entry)
                if entry.name.startswith(".") or key in wanted or key in owned:
                    continue
                if harness not in found.setdefault(key, []):
                    found[key].append(harness)
    for key, harnesses in found.items():
        dest = Path(key)
        if dest.is_symlink():
            if _adoptable(dest, roots):
                actions.append(Action("remove", dest, _pointed(dest), harnesses, None,
                                      "left by an old linker; no longer wanted"))
            else:
                actions.append(Action("skip", dest, None, harnesses, None,
                                      f"symlink to {_link_text(dest)}, not made by agt skills"))
        elif dest.is_dir():
            shape, old = _per_file(dest, roots)
            if shape == "per-file":
                actions.append(Action("remove", dest, old, harnesses, None,
                                      "per-file links left by an old linker; no longer wanted", old))
            elif shape == "mixed":
                actions.append(Action("skip", dest, None, harnesses, None,
                                      "a real directory mixing old links with other files"))
    return actions


def _clear_per_file(dest: Path, skill: Path) -> None:
    """Delete an old per-file install: its links, then the empty folder. Re-checked first, so a
    real file put there since the plan is never deleted."""
    roots = [skill.parent]
    shape, old = _per_file(dest, roots)
    if shape != "per-file" or old != skill:
        raise OSError(f"{dest} changed since the plan; left as it is")
    for entry in dest.iterdir():
        os.unlink(entry)
    dest.rmdir()


def _entry(action: Action) -> dict:
    return {
        "dest": str(action.dest),
        "target": str(action.target),
        "source": action.source,
        "harnesses": list(action.harnesses),
    }


def _replace_symlink(dest: Path, target: Path) -> None:
    temp = dest.parent / f".{dest.name}.agt-skills-{os.getpid()}"
    if os.path.lexists(temp):
        os.unlink(temp)
    os.symlink(target, temp)
    os.replace(temp, dest)


def apply(actions: list[Action], ledger: dict, failures: list[Action] | None = None) -> dict:
    """Make the planned changes; return the new ledger (owned links only).

    Each action that fails is printed and, when `failures` is given, appended to it.
    """
    owned = _owned(ledger)
    links = []
    for action in actions:
        try:
            if action.kind == "create":
                action.dest.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(action.target, action.dest)
                links.append(_entry(action))
            elif action.kind == "retarget":
                _replace_symlink(action.dest, action.target)
                links.append(_entry(action))
            elif action.kind == "noop" and str(action.dest) in owned:
                links.append(_entry(action))
            elif action.kind == "adopt":
                links.append(_entry(action))
            elif action.kind == "migrate":
                _clear_per_file(action.dest, action.old)
                os.symlink(action.target, action.dest)
                links.append(_entry(action))
            elif action.kind == "remove":
                # Re-check right before deleting: only our own link, never what replaced it.
                if action.old is not None and not action.dest.is_symlink() and action.dest.is_dir():
                    _clear_per_file(action.dest, action.old)
                elif action.dest.is_symlink() and _points_at(action.dest, action.target):
                    os.unlink(action.dest)
        except OSError as exc:
            # Keep going, so the ledger still records every link that was made.
            print(f"agt skills: {action.kind} {action.dest}: {exc}", file=sys.stderr)
            if failures is not None:
                failures.append(action)
            # A link we owned and could not change is still ours, pointing where it did.
            if action.kind in ("remove", "retarget") and str(action.dest) in owned:
                links.append(owned[str(action.dest)])
    return {"version": LEDGER_VERSION, "links": links}


def ledger_path(env: Mapping[str, str] = os.environ, home: Path | None = None) -> Path:
    state_home = env.get("XDG_STATE_HOME")
    root = Path(state_home) if state_home else (home or Path.home()) / ".local/state"
    return root / "agent-tools/skill-links.json"


class LedgerError(Exception):
    """The ledger exists but cannot be read."""


def load_ledger(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"version": LEDGER_VERSION, "links": []}
    except (OSError, ValueError) as exc:
        raise LedgerError(f"{path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("links"), list):
        raise LedgerError(f"{path}: expected an object with a links array")
    for number, entry in enumerate(data["links"], 1):
        if not (isinstance(entry, dict)
                and isinstance(entry.get("dest"), str) and isinstance(entry.get("target"), str)):
            raise LedgerError(f"{path}: link {number} needs a dest and a target")
    return data


def save_ledger(path: Path, ledger: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(ledger, file, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    except BaseException:
        if os.path.lexists(temp):
            os.unlink(temp)
        raise


def _line(action: Action) -> str:
    target = action.target if action.target is not None else "-"
    return f"{action.kind:<8} {action.dest.name:<28} {action.dest} -> {target}  ({action.reason})"


USAGE = "usage: agt skills install [--dry-run] | agt skills status"


def main(argv: list[str], root: Path | None = None) -> int:
    root = root or ROOT
    command, flags = (argv[0] if argv else ""), set(argv[1:])
    if command in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    if command not in ("install", "status") or flags - {"--dry-run"} or (command == "status" and flags):
        print(USAGE, file=sys.stderr)
        return 2
    dry_run = "--dry-run" in flags
    home = Path.home()
    try:
        with (root / "manifest.toml").open("rb") as file:
            manifest = tomllib.load(file)
        config_file = user_config.config_path(home=home)
        cfg = user_config.load(config_file)
        if cfg is None and command == "install" and not dry_run:
            harnesses = user_config.detect_harnesses(manifest, home)
            if user_config.write_starter(config_file, harnesses):
                print(f"wrote {config_file} with harnesses: {', '.join(harnesses) or '(none)'}")
            cfg = user_config.load(config_file)
        if cfg is not None:
            errors, _ = user_config.validate(manifest, cfg, config_file, home)
            if errors:
                for error in errors:
                    print(f"agt skills: {config_file}: {error}", file=sys.stderr)
                return 1
        wants, warnings = collect(manifest, cfg, config_file, root, home)
        path = ledger_path(home=home)
        ledger = load_ledger(path)
        actions = plan(wants, ledger, adopt_roots(cfg, config_file, root), scan_roots(manifest, cfg, home))
    except (user_config.ConfigError, LedgerError, OSError, ValueError) as exc:
        print(f"agt skills: {exc}", file=sys.stderr)
        return 1
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    for action in actions:
        line = _line(action)
        if command == "status":
            line += f"  source: {action.source or '-'}; harnesses: {', '.join(action.harnesses) or '-'}"
        print(line)
    if command == "install" and not dry_run:
        failed: list[Action] = []
        new_ledger = apply(actions, ledger, failed)
        try:
            save_ledger(path, new_ledger)
        except OSError as exc:
            print(f"agt skills: {exc}", file=sys.stderr)
            return 1
        if failed:
            print(f"agt skills: {len(failed)} change(s) failed; see above", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
