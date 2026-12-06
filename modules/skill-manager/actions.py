#!/usr/bin/env python3
"""Multi-harness skill/pack locate and uninstall planning.

Dry-run by default. Real changes require an explicit --apply and a named target.
Adapted forks are never deleted silently: they show as skip/confirm.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

HOME = Path.home()

# Surfaces aligned with conversation known-ground + manifest [engines].
HARNESS_SKILL_ROOTS = [
    ("claude-skills", HOME / ".claude" / "skills"),
    ("cursor", HOME / ".cursor" / "skills"),
    ("codex", HOME / ".codex" / "skills"),
    ("agents-shared", HOME / ".agents" / "skills"),
    ("hermes", HOME / ".hermes" / "skills"),
    ("gemini-antigravity", HOME / ".gemini" / "config" / "skills"),
    ("antigravity-cli", HOME / ".gemini" / "antigravity-cli" / "skills"),
    ("dsh", HOME / ".dsh" / "skills"),
]


@dataclass
class Hit:
    harness: str
    path: str
    kind: str  # symlink | directory | file | missing
    target: str | None
    adapted_fork: bool
    proposed_action: str
    note: str


def _read_head(path: Path, n: int = 4000) -> str:
    try:
        return path.read_text(errors="replace")[:n]
    except OSError:
        return ""


def _is_adapted(skill_dir: Path) -> bool:
    skill_md = skill_dir / "SKILL.md" if skill_dir.is_dir() else skill_dir
    if skill_md.is_file() or skill_md.is_symlink():
        text = _read_head(skill_md if not skill_md.is_dir() else skill_dir / "SKILL.md")
    else:
        text = ""
    return bool(
        re.search(r"adapted from", text, re.I)
        or re.search(r"adaptad[oa] (de|from)", text, re.I)
    )


def _hit_for(harness: str, path: Path, action: str) -> Hit:
    if not path.exists() and not path.is_symlink():
        return Hit(harness, str(path), "missing", None, False, "none", "not present")
    kind = "symlink" if path.is_symlink() else ("directory" if path.is_dir() else "file")
    target = str(path.resolve()) if path.exists() else None
    if path.is_symlink():
        try:
            target = str(path.readlink())
        except OSError:
            target = None
    adapted = _is_adapted(path) if path.exists() else False
    if action == "uninstall":
        if harness == "claude-plugin-cache":
            proposed = "skip-plugin-member"
            note = (
                "Skill lives inside a Claude plugin cache — do not rmtree a single member; "
                "disable/uninstall the plugin as a unit after confirmation"
            )
        elif adapted:
            proposed = "skip-confirm"
            note = "Adapted fork — refuse silent delete; confirm with Tiago before --apply"
        elif kind == "symlink":
            proposed = "unlink"
            note = "Remove symlink only (canonical source untouched)"
        elif kind == "directory":
            proposed = "rmtree"
            note = "Remove directory tree at this harness path"
        else:
            proposed = "unlink"
            note = "Remove file"
    elif action == "locate":
        proposed = "report"
        note = "Adapted fork" if adapted else "Present"
    else:
        proposed = "unsupported"
        note = f"action {action} not implemented beyond plan"
    return Hit(harness, str(path), kind, target, adapted, proposed, note)


def find_hits(name: str, action: str) -> list[Hit]:
    hits: list[Hit] = []
    for harness, root in HARNESS_SKILL_ROOTS:
        hits.append(_hit_for(harness, root / name, action))

    # Claude plugin installs that contain a skill directory named `name`.
    plugins = HOME / ".claude" / "plugins" / "cache"
    if plugins.is_dir():
        for skill_md in plugins.glob(f"*/*/*/skills/{name}/SKILL.md"):
            hits.append(_hit_for("claude-plugin-cache", skill_md.parent, action))
        # Also marketplace-style: .../plugin/skills/name
        for skill_md in plugins.glob(f"*/*/skills/{name}/SKILL.md"):
            hits.append(_hit_for("claude-plugin-cache", skill_md.parent, action))

    # Deduplicate by resolved path string when both exist.
    seen: set[str] = set()
    unique: list[Hit] = []
    for h in hits:
        key = h.path
        if key in seen:
            continue
        seen.add(key)
        unique.append(h)
    return unique


def apply_uninstall(hits: list[Hit], *, force_adapted: bool) -> list[dict]:
    results = []
    for h in hits:
        if h.kind == "missing" or h.proposed_action in (
            "none",
            "report",
            "skip-plugin-member",
        ):
            results.append({**asdict(h), "applied": False, "result": "skipped"})
            continue
        if h.proposed_action == "skip-confirm" and not force_adapted:
            results.append(
                {
                    **asdict(h),
                    "applied": False,
                    "result": "blocked: adapted fork needs --force-adapted",
                }
            )
            continue
        path = Path(h.path)
        try:
            if path.is_symlink() or path.is_file():
                path.unlink()
                results.append({**asdict(h), "applied": True, "result": "unlinked"})
            elif path.is_dir():
                shutil.rmtree(path)
                results.append({**asdict(h), "applied": True, "result": "rmtree"})
            else:
                results.append({**asdict(h), "applied": False, "result": "unknown kind"})
        except OSError as e:
            results.append({**asdict(h), "applied": False, "result": f"error: {e}"})
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Locate or plan uninstall of a skill/pack across harnesses (dry-run default)."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    locate = sub.add_parser("locate", help="List hits for a skill name")
    locate.add_argument("name", help="Skill directory / declared name")

    uninstall = sub.add_parser("uninstall", help="Plan (or apply) uninstall across harnesses")
    uninstall.add_argument("name", help="Skill directory / declared name")
    uninstall.add_argument(
        "--apply",
        action="store_true",
        help="Perform the planned removals (default is dry-run)",
    )
    uninstall.add_argument(
        "--force-adapted",
        action="store_true",
        help="With --apply, also remove paths flagged as adapted forks",
    )

    args = parser.parse_args(argv)
    action = "locate" if args.cmd == "locate" else "uninstall"
    hits = find_hits(args.name, action)
    present = [h for h in hits if h.kind != "missing"]

    report: dict = {
        "command": args.cmd,
        "name": args.name,
        "dry_run": not (args.cmd == "uninstall" and args.apply),
        "export_is_not_authorization": True,
        "hits_present": len(present),
        "hits": [asdict(h) for h in hits if h.kind != "missing" or args.cmd == "locate"],
    }

    if args.cmd == "uninstall" and args.apply:
        report["applied"] = apply_uninstall(hits, force_adapted=args.force_adapted)
        report["dry_run"] = False
    elif args.cmd == "uninstall":
        report["plan"] = [asdict(h) for h in present]
        report["note"] = (
            "Dry-run only. Re-run with --apply to execute. "
            "Adapted forks stay blocked unless --force-adapted."
        )

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
