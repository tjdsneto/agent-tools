#!/usr/bin/env python3
"""agt skills: link agent-tools' skills and the user's skill folders into each enabled harness.

Every link is a directory symlink <skill_root>/<name> -> <source>/<name>. Each link this
tool makes is recorded in a ledger. Legacy installs from declared sources can also be adopted.
"""

from __future__ import annotations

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
from modules.skills import generated, naming  # noqa: E402

AGENT_TOOLS = "agent-tools"
LEDGER_VERSION = 1


class Want(NamedTuple):
    name: str  # the installed name: the skill's folder name, with its source's prefix if any
    target: Path  # the source skill folder, or its generated folder
    dest: Path
    harnesses: list[str]
    source: str
    skill: Path  # the source skill folder
    generated: bool = False  # target is a generated folder built from skill


class Action(NamedTuple):
    kind: str  # create | noop | adopt | migrate | retarget | regenerate | skip | remove
    dest: Path
    target: Path | None
    harnesses: list[str]
    source: str | None
    reason: str
    # migrate, and remove of a per-file folder: the skill folder its links point into.
    old: Path | None = None
    blocked: bool = False
    replacements: tuple[Action, ...] = ()
    skill: Path | None = None  # the source skill folder
    generated: bool = False  # target is a generated folder built from skill


def _accepts_user_sources(spec: dict) -> bool:
    return spec.get("user_sources", True) is not False


def _skill_names(folder: Path) -> list[str]:
    """Skill folders in a source: <folder>/<name>/SKILL.md, name not starting with a dot."""
    return sorted(
        entry.name for entry in folder.iterdir()
        if not entry.name.startswith(".") and entry.is_dir() and (entry / "SKILL.md").is_file()
    )


def _agent_tools_skills(folder: Path) -> tuple[dict[str, Path], list[str]]:
    """Skill folders in agent-tools' skills/: <family>/<name>/SKILL.md or top-level <name>/SKILL.md."""
    found: dict[str, Path] = {}
    warnings: list[str] = []
    for entry in sorted(folder.iterdir()):
        if entry.name.startswith(".") or not entry.is_dir():
            continue
        if (entry / "SKILL.md").is_file():
            found[entry.name] = entry
            continue
        for sub in sorted(entry.iterdir()):
            if sub.name.startswith(".") or not sub.is_dir() or not (sub / "SKILL.md").is_file():
                continue
            if sub.name in found:
                warnings.append(f"skill {sub.name}: {found[sub.name]} wins over {sub}; skipped")
                continue
            found[sub.name] = sub
    return found, warnings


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
        if harness == "hermes" and not (skill_root.is_dir() or skill_root.is_symlink()):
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
    """Folders whose skills this tool links: a link into one of them counts as its own.
    Each harness's folder of generated skills counts too."""
    built = generated.generated_root()
    harness_dirs = sorted(path for path in built.iterdir() if path.is_dir()) if built.is_dir() else []
    return [root / "skills"] + [source.path for source in user_config.sources(cfg, config_file)] + harness_dirs


def _naming(manifest: dict, harness: str) -> tuple[str, str]:
    """How a harness names a skill ("folder" or "frontmatter") and the separator its prefix takes."""
    spec = manifest.get("harness", {}).get(harness, {})
    return spec.get("skill_name", "frontmatter"), spec.get("prefix_separator", ":")


def _renameable(skill: Path) -> bool:
    try:
        text = (skill / "SKILL.md").read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return naming.rewrite_name(text, "x") is not None


def collect(
    manifest: dict, cfg: dict | None, config_file: Path, root: Path, home: Path,
) -> tuple[list[Want], list[str]]:
    """What should be linked where, and warnings (missing sources, bad prefixes, name collisions)."""
    warnings: list[str] = []
    enabled = user_config.enabled_harnesses(manifest, cfg, home)
    catalog = manifest.get("harness", {})
    roots = harness_roots(manifest, cfg, home)
    built = generated.generated_root(home=home)

    # Each provider: its label, folder and prefix, and for each skill name the harnesses and folder.
    providers: list[tuple[str, Path, str | None, dict[str, list[str]], dict[str, Path]]] = []
    skill_dir = root / "skills"
    engines_of = {name: spec.get("engines", []) for name, spec in manifest.get("skill", {}).items()}
    own_prefix = manifest.get("skills", {}).get("prefix")
    if own_prefix is not None and not naming.valid_prefix(own_prefix):
        warnings.append(f"manifest [skills].prefix {own_prefix!r} is not valid; agent-tools skills installed without it")
        own_prefix = None
    if skill_dir.is_dir():
        own_dirs, own_warnings = _agent_tools_skills(skill_dir)
        warnings.extend(own_warnings)
        providers.append((AGENT_TOOLS, skill_dir, own_prefix, {
            name: list(engines_of.get(name, [])) for name in own_dirs
        }, own_dirs))
    for raw, source in zip(_raw_source_paths(cfg), user_config.sources(cfg, config_file)):
        if not source.path.is_dir():
            problem = "is not a folder" if os.path.lexists(source.path) else "does not exist"
            warnings.append(f"skill source {raw} {problem} ({source.path}); skipped")
            continue
        if source.prefix is not None and not naming.valid_prefix(source.prefix):
            warnings.append(f"skill source {raw} has an invalid prefix {source.prefix!r}; skipped")
            continue
        if source.engines is None:
            harnesses = [h for h in enabled if _accepts_user_sources(catalog.get(h, {}))]
        else:
            harnesses = [h for h in enabled if h in source.engines]
        names = _skill_names(source.path)
        providers.append((raw, source.path, source.prefix,
                          {name: harnesses for name in names},
                          {name: source.path / name for name in names}))

    wants: dict[Path, Want] = {}
    for label, folder, prefix, skills, skill_dirs in providers:
        for name, harnesses in skills.items():
            skill = skill_dirs[name]
            for harness in harnesses:
                if harness not in roots:
                    continue
                mode, separator = _naming(manifest, harness)
                installed = naming.installed_name(name, prefix, separator)
                is_generated = bool(prefix) and mode != "folder"
                if is_generated and not _renameable(skill):
                    message = f"skill {name} ({skill}) has no frontmatter name: to rewrite; not installed in {harness}"
                    if message not in warnings:
                        warnings.append(message)
                    continue
                target = built / harness / installed if is_generated else skill
                dest = roots[harness] / installed
                held = wants.get(dest)
                if held is None:
                    wants[dest] = Want(installed, target, dest, [harness], label, skill, is_generated)
                elif held.skill == skill and held.generated == is_generated:
                    if harness not in held.harnesses:
                        held.harnesses.append(harness)
                else:
                    message = f"skill {installed}: {held.skill} wins over {skill} ({label}) at {dest}"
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


def _inside(
    path: Path, roots: list[Path], grouped_roots: frozenset[Path] = frozenset(),
) -> tuple[Path, int] | None:
    """The skill folder (<root>/<name> or <root>/<family>/<name>) holding path, and depth below it."""
    for root in roots:
        if path.is_relative_to(root):
            parts = path.relative_to(root).parts
            if parts and not parts[0].startswith("."):
                if (
                    root in grouped_roots
                    and len(parts) >= 2
                    and not parts[1].startswith(".")
                    and not (root / parts[0] / "SKILL.md").is_file()
                    and (
                        (root / parts[0] / parts[1]).is_dir()
                        or (len(parts) >= 3 and not (root / parts[0] / parts[1]).is_file())
                    )
                ):
                    return root / parts[0] / parts[1], len(parts) - 1
                return root / parts[0], len(parts)
    return None


def _adoptable(
    link: Path, roots: list[Path], grouped_roots: frozenset[Path] = frozenset(),
) -> Path | None:
    """The skill folder a symlink points at, when that folder is a skill of an adopt root."""
    found = _inside(_pointed(link), roots, grouped_roots)
    return found[0] if found and found[1] == 1 else None


def _per_file(
    folder: Path, roots: list[Path], grouped_roots: frozenset[Path] = frozenset(),
) -> tuple[str, Path | None]:
    """Sort a real folder: ("per-file", skill) when every entry is a symlink into one skill
    folder of an adopt root (an old linker's per-file install); ("mixed", None) when some entry
    links into an adopt root but not all fit; ("other", None) otherwise, an empty folder included."""
    entries = list(folder.iterdir())
    skills: set[Path] = set()
    fits = 0
    for entry in entries:
        found = _inside(_pointed(entry), roots, grouped_roots) if entry.is_symlink() else None
        if found and found[1] >= 2:
            skills.add(found[0])
            fits += 1
    if not skills:
        return "other", None
    if fits == len(entries) and len(skills) == 1:
        return "per-file", skills.pop()
    return "mixed", None


def _symlinked_directory(path: Path) -> Path | None:
    return next((folder for folder in (*reversed(path.parents), path) if folder.is_symlink()), None)


class Walk(NamedTuple):
    reached: Path | None  # the real path it ends at; None when the links loop or an entry is gone
    visited: list[Path]  # every entry passed on the way, links included
    gone: Path | None = None  # the entry the plan removes that stopped it


def _walk(path: Path, overlay: Mapping[Path, Path | None] | None = None) -> Walk:
    """Resolve path one name at a time, as the filesystem will be after the changes in overlay:
    an entry mapped to a target becomes a link to it, one mapped to None is gone."""
    overlay = overlay or {}
    current = Path(path.anchor)
    pending = list(reversed(path.parts[1:]))
    visited: list[Path] = []
    followed = 0
    while pending:
        part = pending.pop()
        if part == "..":
            current = current.parent
            continue
        if part == ".":
            continue
        entry = current / part
        visited.append(entry)
        if entry in overlay:
            if overlay[entry] is None:
                return Walk(None, visited, entry)
            text = str(overlay[entry])
        else:
            text = _link_text(entry)
        if text is None:
            current = entry
            continue
        followed += 1
        if followed > 40:
            return Walk(None, visited)
        target = Path(text)
        if target.is_absolute():
            current = Path(target.anchor)
            target = target.relative_to(current)
        pending.extend(reversed(target.parts))
    return Walk(current, visited)


def _uses_install(path: Path, install: Path) -> bool:
    """Check whether path reaches the old install while resolving symlinks."""
    walk = _walk(path)
    return walk.reached is None or install in walk.visited


def _works(install: Path, overlay: Mapping[Path, Path | None] | None = None) -> bool:
    """install/SKILL.md reads as a file, now or (with overlay) after the planned changes."""
    reached = _walk(install / "SKILL.md", overlay).reached
    return reached is not None and reached.is_file()


def _usable_replacement(action: Action, legacy: Path) -> bool:
    skill_md = action.dest / "SKILL.md"
    return (
        not _symlinked_directory(action.dest.parent)
        and _points_at(action.dest, action.target)
        and skill_md.is_file()
        and not _uses_install(skill_md, legacy)
    )


def _same_path(a: Path | None, b: Path | None) -> bool:
    return a is not None and b is not None and os.path.realpath(a) == os.path.realpath(b)


def _attach_replacements(
    actions: list[Action], wanted: set[str], scan_roots: dict[str, list[Path]],
) -> list[Action]:
    """A removal from a legacy root waits for the link that replaces it in the current root."""
    planned: dict[Path, list[Action]] = {}
    for action in actions:
        if str(action.dest) in wanted:
            planned.setdefault(action.dest.parent, []).append(action)
    # A folder can be the legacy root for more than one harness.
    current_roots: dict[Path, set[Path]] = {}
    for folders in scan_roots.values():
        for legacy in folders[1:]:
            current_roots.setdefault(legacy, set()).add(folders[0])
    for index, action in enumerate(actions):
        if action.kind != "remove" or action.dest.parent not in current_roots:
            continue
        # The replacement has the same name, or, under a prefix, the same source skill.
        source = action.skill or action.target
        replacements = tuple(
            candidate for root in sorted(current_roots[action.dest.parent])
            for candidate in planned.get(root, ())
            if candidate.dest.name == action.dest.name or _same_path(candidate.skill, source)
        )
        if replacements:
            actions[index] = action._replace(
                replacements=replacements, reason="left by an old linker; remove after replacement is usable",
            )
    return actions


_INSTALLS = ("create", "retarget", "migrate")


def _overlay(actions: list[Action]) -> dict[Path, Path | None]:
    """The planned end state: each changed destination, mapped to its new target or to None."""
    found: dict[Path, Path | None] = {}
    for action in actions:
        if action.kind in _INSTALLS:
            found[action.dest] = action.target
        elif action.kind == "remove":
            found[action.dest] = None
    return found


def _settle(actions: list[Action], scan_roots: dict[str, list[Path]]) -> list[Action]:
    """Refuse every planned change that would leave a skill unreadable once the whole plan is
    applied: a new link that loops or rests on a link this run removes, a legacy link removed
    before its replacement works, or a removal or retarget that a skill working now reads through.
    A refused change becomes a blocked skip, which keeps what is there and fails the install."""
    actions = list(actions)
    # Every skill that works now, and the entries it is read through.
    survivors: dict[Path, list[Path]] = {}
    candidates = [action.dest for action in actions]
    for folders in scan_roots.values():
        for folder in folders:
            if folder.is_dir() and not _symlinked_directory(folder):
                candidates += [entry for entry in sorted(folder.iterdir()) if not entry.name.startswith(".")]
    for entry in dict.fromkeys(candidates):
        walk = _walk(entry / "SKILL.md")
        if walk.reached is not None and walk.reached.is_file():
            survivors[entry] = walk.visited
    while True:
        overlay = _overlay(actions)
        at = {action.dest: index for index, action in enumerate(actions) if action.dest in overlay}
        blocks: dict[int, str] = {}
        # A legacy link goes only once its replacement is in place and works without it.
        for index, action in enumerate(actions):
            if action.kind != "remove" or not action.replacements:
                continue
            for replacement in action.replacements:
                now = next(a for a in actions if a.dest == replacement.dest)
                if now.kind == "skip" or not _works(replacement.dest, overlay):
                    blocks.setdefault(index, f"kept legacy install; replacement unavailable at {replacement.dest}")
                    break
        # A skill that works now keeps working: keep every change on the way it is read.
        for entry, visited in survivors.items():
            if entry in overlay or _works(entry, overlay):
                continue
            for path in visited:
                if path in at:
                    blocks.setdefault(at[path], f"kept: {entry} is read through it")
        # What this run links must work: keep a removed link it rests on, or refuse the link.
        for index, action in enumerate(actions):
            if action.kind not in _INSTALLS:
                continue
            if action.generated:
                # apply builds the folder before it links it; what must exist now is the source.
                if action.skill is None or not (action.skill / "SKILL.md").is_file():
                    blocks.setdefault(index, f"{action.skill} has no readable SKILL.md to build from; left as it is")
                continue
            walk = _walk(action.dest / "SKILL.md", overlay)
            if walk.gone is not None:
                blocks.setdefault(at[walk.gone], f"kept: {action.dest} is read through it")
            elif walk.reached is None or not walk.reached.is_file():
                blocks.setdefault(index, f"{action.target} would not give a readable SKILL.md here; left as it is")
        if not blocks:
            return actions
        for index, reason in blocks.items():
            actions[index] = actions[index]._replace(kind="skip", blocked=True, reason=reason)


def plan(
    wants: list[Want],
    ledger: dict,
    adopt_roots: list[Path] = (),
    scan_roots: dict[str, list[Path]] | None = None,
    grouped_roots: tuple[Path, ...] = (),
) -> list[Action]:
    """What to do at each destination.

    adopt_roots: folders whose links count as this tool's own (agent-tools' skills/ and every
    declared source). scan_roots: per enabled harness, the folders to look in for links an old
    linker left (its skill root, then its legacy roots). grouped_roots: roots whose skills sit one
    family folder deeper (<root>/<family>/<name>).
    """
    owned = _owned(ledger)
    roots = [Path(os.path.realpath(root)) for root in adopt_roots]
    grouped = frozenset(Path(os.path.realpath(root)) for root in grouped_roots)
    actions: list[Action] = []
    wanted = set()
    # Generated folders a want links: a removal unlinks its own link but keeps these.
    kept = {os.path.realpath(want.target) for want in wants if want.generated}

    def ours(folder: Path | None) -> bool:
        return folder is not None and generated.owns(folder) and os.path.realpath(folder) not in kept

    for want in wants:
        dest, key = want.dest, str(want.dest)
        wanted.add(key)
        harnesses = list(want.harnesses)
        first = len(actions)
        symlinked = _symlinked_directory(dest.parent)
        if symlinked is not None:
            actions.append(Action("skip", dest, want.target, harnesses, want.source,
                                  f"skill root passes through symlinked directory {symlinked}", blocked=True))
        elif not os.path.lexists(dest):
            actions.append(Action("create", dest, want.target, harnesses, want.source, "new"))
        elif dest.is_symlink():
            if _points_at(dest, want.target):
                if want.generated and not generated.is_current(want.target, want.skill):
                    actions.append(Action("regenerate", dest, want.target, harnesses, want.source,
                                          "SKILL.md or its entries changed since it was built"))
                elif key in owned:
                    actions.append(Action("noop", dest, want.target, harnesses, want.source, "linked"))
                else:
                    actions.append(Action("adopt", dest, want.target, harnesses, want.source,
                                          "already linked; recorded in the ledger"))
            elif key in owned and _points_at(dest, Path(owned[key]["target"])):
                actions.append(Action(
                    "retarget", dest, want.target, harnesses, want.source, f"was {_link_text(dest)}",
                ))
            elif key not in owned and _adoptable(dest, roots, grouped):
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
            shape, old = _per_file(dest, roots, grouped) if dest.is_dir() else ("other", None)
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
        for index in range(first, len(actions)):
            actions[index] = actions[index]._replace(skill=want.skill, generated=want.generated)
    for key, entry in owned.items():
        if key in wanted:
            continue
        dest, target = Path(key), Path(entry["target"])
        harnesses = list(entry.get("harnesses", []))
        extra = {"skill": Path(entry["skill"]) if entry.get("skill") else None,
                 "generated": bool(entry.get("generated")) and ours(target)}
        symlinked = _symlinked_directory(dest.parent)
        if symlinked is not None:
            actions.append(Action("skip", dest, target, harnesses, entry.get("source"),
                                  f"skill root passes through symlinked directory {symlinked}", blocked=True, **extra))
        elif not os.path.lexists(dest):
            if extra["generated"]:
                actions.append(Action("remove", dest, target, harnesses, entry.get("source"),
                                      "link already gone; removing its generated folder", **extra))
            else:
                actions.append(Action("skip", dest, target, harnesses, entry.get("source"),
                                      "already gone; dropped from the ledger", **extra))
        elif dest.is_symlink() and _points_at(dest, target):
            actions.append(Action("remove", dest, target, harnesses, entry.get("source"), "no longer wanted", **extra))
        else:
            actions.append(Action("skip", dest, target, harnesses, entry.get("source"),
                                  "changed since it was linked; dropped from the ledger", **extra))
    # Links an old linker left in a scanned folder that nothing above has dealt with.
    found: dict[str, list[str]] = {}
    blocked_roots: dict[Path, list[str]] = {}
    for harness, folders in (scan_roots or {}).items():
        for folder in folders:
            if _symlinked_directory(folder):
                blocked_roots.setdefault(folder, []).append(harness)
                continue
            if not folder.is_dir():
                continue
            for entry in sorted(folder.iterdir()):
                key = str(entry)
                if entry.name.startswith(".") or key in wanted or key in owned:
                    continue
                if harness not in found.setdefault(key, []):
                    found[key].append(harness)
    for folder, harnesses in blocked_roots.items():
        actions.append(Action("skip", folder, None, harnesses, None,
                              "skill root passes through a symlinked directory", blocked=True))
    for key, harnesses in found.items():
        dest = Path(key)
        if dest.is_symlink():
            if _adoptable(dest, roots, grouped):
                pointed = _pointed(dest)
                marker = generated.read_marker(pointed) if ours(pointed) else None
                actions.append(Action("remove", dest, pointed, harnesses, None,
                                      "left by an old linker; no longer wanted",
                                      generated=marker is not None,
                                      skill=Path(marker["source"]) if marker and marker.get("source") else None))
            else:
                actions.append(Action("skip", dest, None, harnesses, None,
                                      f"symlink to {_link_text(dest)}, not made by agt skills"))
        elif dest.is_dir():
            shape, old = _per_file(dest, roots, grouped)
            if shape == "per-file":
                actions.append(Action("remove", dest, old, harnesses, None,
                                      "per-file links left by an old linker; no longer wanted", old))
            elif shape == "mixed":
                actions.append(Action("skip", dest, None, harnesses, None,
                                      "a real directory mixing old links with other files"))
    return _settle(_attach_replacements(actions, wanted, scan_roots or {}), scan_roots or {})


def _check_per_file(dest: Path, skill: Path) -> None:
    if dest.is_symlink() or not dest.is_dir() or _per_file(dest, [skill.parent]) != ("per-file", skill):
        raise OSError(f"{dest} changed since the plan; left as it is")


def _clear_per_file(dest: Path) -> None:
    for entry in dest.iterdir():
        if not entry.is_symlink():
            raise OSError(f"{entry} is no longer a symlink; left as it is")
        entry.unlink()
    dest.rmdir()


def _migrate_per_file(dest: Path, target: Path, old: Path) -> None:
    # Prepare the replacement before moving the working install aside. Keep the backup if
    # restoration itself fails, so the user's links remain recoverable.
    staging = Path(tempfile.mkdtemp(prefix=f".{dest.name}.agt-skills-", dir=dest.parent))
    replacement = staging / "replacement"
    backup = staging / "previous"
    try:
        replacement.symlink_to(target)
        skill_md = replacement / "SKILL.md"
        if not skill_md.is_file() or _uses_install(skill_md, dest):
            raise OSError(f"{target} has no usable SKILL.md independent of {dest}")
        _check_per_file(dest, old)
        dest.rename(backup)
        try:
            replacement.replace(dest)
        except OSError:
            if not os.path.lexists(dest):
                backup.rename(dest)
            raise
        _clear_per_file(backup)
    finally:
        replacement.unlink(missing_ok=True)
        if not os.path.lexists(backup):
            staging.rmdir()


def _entry(action: Action) -> dict:
    entry = {
        "dest": str(action.dest),
        "target": str(action.target),
        "source": action.source,
        "harnesses": list(action.harnesses),
    }
    if action.generated:
        entry.update(skill=str(action.skill), generated=True)
    return entry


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
            if action.kind == "skip":
                if action.blocked:
                    raise OSError(action.reason)
                continue
            symlinked = _symlinked_directory(action.dest.parent)
            if symlinked is not None:
                raise OSError(f"skill root passes through symlinked directory {symlinked}")
            if action.generated and action.kind in ("create", "retarget", "regenerate"):
                generated.build(action.skill, action.target, action.dest.name)
            if action.kind == "create":
                action.dest.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(action.target, action.dest)
                links.append(_entry(action))
            elif action.kind == "regenerate":
                links.append(_entry(action))
            elif action.kind == "retarget":
                # Re-check right before replacing: the new target must not read through this link.
                skill_md = action.target / "SKILL.md"
                if not skill_md.is_file() or _uses_install(skill_md, action.dest):
                    raise OSError(f"{action.target} has no readable SKILL.md independent of this link")
                _replace_symlink(action.dest, action.target)
                links.append(_entry(action))
            elif action.kind == "noop" and str(action.dest) in owned:
                links.append(_entry(action))
            elif action.kind == "adopt":
                links.append(_entry(action))
            elif action.kind == "migrate":
                _migrate_per_file(action.dest, action.target, action.old)
                links.append(_entry(action))
            elif action.kind == "remove":
                # Re-check right before deleting: only our own link, never what replaced it.
                for replacement in action.replacements:
                    if not _usable_replacement(replacement, action.dest):
                        raise OSError(f"kept legacy install; replacement unavailable at {replacement.dest}")
                if action.old is not None:
                    _check_per_file(action.dest, action.old)
                    _clear_per_file(action.dest)
                elif action.dest.is_symlink() and _points_at(action.dest, action.target):
                    os.unlink(action.dest)
                if action.generated and action.target is not None and os.path.lexists(action.target):
                    generated.remove(action.target)
        except (OSError, ValueError) as exc:
            # Keep going, so the ledger still records every link that was made.
            print(f"agt skills: {action.kind} {action.dest}: {exc}", file=sys.stderr)
            if failures is not None:
                failures.append(action)
            # A link we owned and could not change is still ours, pointing where it did.
            if str(action.dest) in owned:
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


def _line(action: Action, kind: str | None = None) -> str:
    target = action.target if action.target is not None else "-"
    line = f"{kind or action.kind:<8} {action.dest.name:<28} {action.dest} -> {target}  ({action.reason})"
    if action.generated and action.skill is not None:
        line += f"  (from {action.skill})"
    return line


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
            if missing := user_config.missing_harnesses(cfg):
                print(f"warning: {config_file}: {missing}", file=sys.stderr)
        wants, warnings = collect(manifest, cfg, config_file, root, home)
        path = ledger_path(home=home)
        ledger = load_ledger(path)
        actions = plan(
            wants, ledger, adopt_roots(cfg, config_file, root), scan_roots(manifest, cfg, home),
            grouped_roots=(root / "skills",),
        )
    except (user_config.ConfigError, LedgerError, OSError, ValueError) as exc:
        print(f"agt skills: {exc}", file=sys.stderr)
        return 1
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    for action in actions:
        line = _line(action, "stale" if command == "status" and action.kind == "regenerate" else None)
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
