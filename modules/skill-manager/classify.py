#!/usr/bin/env python3
"""Functional grouping proposals only — never installation actions.

Unknown inventory skills go into the `unclassified` group.
Seed names absent from the current inventory are dropped with a warning.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
SEED = ROOT / "data" / "group-seed.json"


def main() -> int:
    inventory_path = OUT / "inventory.json"
    if not inventory_path.is_file():
        print("error: run inventory.py first (missing out/inventory.json)", file=sys.stderr)
        return 1
    inventory = json.loads(inventory_path.read_text())
    seed = json.loads(SEED.read_text())

    by_name: dict[str, str] = {}
    groups = []
    for g in seed["groups"]:
        members = []
        for name in g["skills"]:
            if name in by_name:
                print(f"error: duplicate seed name {name}", file=sys.stderr)
                return 1
            by_name[name] = g["id"]
            members.append(name)
        groups.append(
            {
                "id": g["id"],
                "title": g["title"],
                "scope_proposal": g["scope_proposal"],
                "reason": g["reason"],
                "skills": members,
            }
        )

    actual = {s["name"] for s in inventory["skills"]}
    missing = sorted(actual - set(by_name))
    extra = sorted(set(by_name) - actual)

    # Drop seed names not present this run.
    if extra:
        for g in groups:
            g["skills"] = [n for n in g["skills"] if n in actual]
        by_name = {n: gid for n, gid in by_name.items() if n in actual}

    unclassified = {
        "id": "unclassified",
        "title": "Ainda sem grupo (coletadas nesta máquina)",
        "scope_proposal": "on-demand",
        "reason": (
            "Skills presentes no inventário atual que ainda não têm grupo semântico no seed. "
            "Proposta só — não é autorização de uninstall."
        ),
        "skills": missing,
    }
    for name in missing:
        by_name[name] = "unclassified"
    if missing:
        groups.append(unclassified)
    else:
        # Keep the bucket visible but empty so the UI filter stays stable across regenerations.
        unclassified["skills"] = []
        groups.append(unclassified)

    result = {
        "groups": groups,
        "by_name": by_name,
        "scope_labels": seed["scope_labels"],
        "proposal_only": True,
        "unclassified": missing,
        "seed_not_present": extra,
    }
    out_path = OUT / "functional-groups.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    summary = {
        "groups": len(groups),
        "skills": len(by_name),
        "unclassified": len(missing),
        "seed_not_present": len(extra),
        "out": str(out_path),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if missing:
        print(f"warning: {len(missing)} unclassified skill(s)", file=sys.stderr)
        for name in missing[:20]:
            print(f"  - {name}", file=sys.stderr)
        if len(missing) > 20:
            print(f"  … and {len(missing) - 20} more", file=sys.stderr)
    if extra:
        print(f"warning: {len(extra)} seed name(s) not on this machine (dropped)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
