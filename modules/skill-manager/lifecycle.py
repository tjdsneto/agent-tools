#!/usr/bin/env python3
"""Lifecycle kind of each skill: what would make it obsolete (ana issue 0126).

- scaffold: makes up for a limit of today's model. Obsolete when a better model no longer needs it.
- knowledge: describes what no model can see (a private tool, process or repo convention).
  Obsolete when that tool or process changes, not when the model improves.
- taste: a choice of Tiago's that no intelligence derives. Obsolete only when he changes his mind.

One skill, one kind. The kind lives in data/lifecycle.json, not in folders or frontmatter, so it
also covers third-party plugin skills nobody here edits. It is keyed by the same skill name as
data/group-seed.json.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "lifecycle.json"

KINDS = ("scaffold", "knowledge", "taste")
UNKNOWN = "unknown"

# What the UI shows for each kind, in the order it lists them.
LABELS = [
    {
        "id": "scaffold",
        "title": "Scaffold",
        "expires": "quando o modelo melhora",
        "description": "Compensa um limite do modelo atual. Candidata a descarte quando um modelo novo passa sem ela.",
    },
    {
        "id": "knowledge",
        "title": "Knowledge",
        "expires": "quando a ferramenta ou o processo muda",
        "description": "Descreve o que o modelo não tem como ver: ferramenta interna, processo privado, convenção de repo.",
    },
    {
        "id": "taste",
        "title": "Taste",
        "expires": "quando o Tiago muda de ideia",
        "description": "Uma escolha do Tiago que nenhuma inteligência deduz.",
    },
    {
        "id": UNKNOWN,
        "title": "Sem tipo",
        "expires": "—",
        "description": "Ainda não classificada em data/lifecycle.json.",
    },
]


class LifecycleError(ValueError):
    """data/lifecycle.json breaks the contract; the message lists every problem."""


def load(path: Path = DATA) -> dict[str, dict]:
    """Read and validate the lifecycle table: skill name -> {kind, why}."""
    return read(path)[0]


def read(path: Path = DATA) -> tuple[dict[str, dict], dict[str, str]]:
    """Validate the whole file; return (skill name -> {kind, why}, skill name -> doubt).

    `pending` holds skills whose kind waits on Tiago: each value is the doubt, in words.
    A pending skill has no kind yet, so it shows as `unknown` until it moves to `skills`.
    """
    path = Path(path)
    duplicates: list[str] = []

    def keep_duplicates(items):
        obj = {}
        for key, value in items:
            if key in obj:
                duplicates.append(key)
            obj[key] = value
        return obj

    raw = json.loads(path.read_text(), object_pairs_hook=keep_duplicates)
    skills = raw.get("skills") if isinstance(raw, dict) else None
    if not isinstance(skills, dict):
        raise LifecycleError(f"{path}: expected an object with a 'skills' map")

    problems = [f"{name}: listed twice" for name in duplicates]
    table: dict[str, dict] = {}
    for name, entry in skills.items():
        if not isinstance(entry, dict):
            problems.append(f"{name}: entry must be an object with kind and why")
            continue
        kind = entry.get("kind")
        why = entry.get("why")
        ok = True
        if isinstance(kind, list):
            problems.append(f"{name}: one kind per skill, got {kind}")
            ok = False
        elif kind not in KINDS:
            problems.append(f"{name}: kind {kind!r} is not one of {', '.join(KINDS)}")
            ok = False
        if not isinstance(why, str) or not why.strip():
            problems.append(f"{name}: missing why")
            ok = False
        if ok and isinstance(why, str):
            table[name] = {"kind": kind, "why": why.strip()}

    pending_raw = raw.get("pending", {})
    pending: dict[str, str] = {}
    if not isinstance(pending_raw, dict):
        problems.append("pending: expected a map of skill name -> doubt")
        pending_raw = {}
    for name, doubt in pending_raw.items():
        if not isinstance(doubt, str) or not doubt.strip():
            problems.append(f"{name}: pending without the doubt written")
        elif name in skills:
            problems.append(f"{name}: both classified and pending")
        else:
            pending[name] = doubt.strip()
    if problems:
        raise LifecycleError(f"{path}:\n" + "\n".join(f"  - {p}" for p in problems))
    return table, pending


def coverage(names: list[str], table: dict[str, dict], pending: dict[str, str]) -> dict:
    """Which installed skills have a kind, wait on Tiago, or are missing from the file."""
    installed = set(names)
    return {
        "installed": len(installed),
        "classified": len(installed & set(table)),
        "pending": sorted(installed & set(pending)),
        "missing": sorted(installed - set(table) - set(pending)),
        "kinds": {k: sum(1 for n in installed if table.get(n, {}).get("kind") == k) for k in KINDS},
    }


def annotate(skills: list[dict], table: dict[str, dict]) -> list[str]:
    """Set skill["lifecycle"] on every inventory skill; return table names not installed here."""
    for skill in skills:
        entry = table.get(skill["name"])
        skill["lifecycle"] = (
            {"kind": entry["kind"], "why": entry["why"]} if entry else {"kind": UNKNOWN, "why": None}
        )
    return sorted(set(table) - {s["name"] for s in skills})


def main(argv: list[str] | None = None) -> int:
    """`python3 lifecycle.py coverage`: count installed skills with no kind and not pending (should be 0)."""
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Lifecycle kind coverage of the current inventory.")
    parser.add_argument("command", choices=["coverage"])
    parser.add_argument("--inventory", type=Path, default=ROOT / "out" / "inventory.json")
    parser.add_argument("--data", type=Path, default=DATA)
    args = parser.parse_args(argv)

    try:
        table, pending = read(args.data)
    except LifecycleError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if not args.inventory.is_file():
        print(f"error: {args.inventory} missing; run inventory.py first", file=sys.stderr)
        return 1
    names = [s["name"] for s in json.loads(args.inventory.read_text())["skills"]]
    report = coverage(names, table, pending)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
