#!/usr/bin/env python3
"""Score a context-clarity run JSON against its scenario rubric.json.

Check kinds:
  any_of       — at least one needle appears (default if kind omitted)
  earliest_of  — among candidate groups, the earliest match must be priority=true
                 (priority order, not mere keyword presence)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def norm(text: str) -> str:
    return text.casefold()


def first_index(body: str, needles: list[str]) -> int | None:
    hits = [body.find(norm(n)) for n in needles]
    hits = [i for i in hits if i >= 0]
    return min(hits) if hits else None


def check_passes(text: str, check: dict) -> bool:
    body = norm(text)
    kind = check.get("kind") or "any_of"

    if kind == "any_of":
        needles = check.get("any_of") or []
        return any(norm(n) in body for n in needles)

    if kind == "earliest_of":
        earliest_pos: int | None = None
        earliest_priority: bool | None = None
        for cand in check.get("candidates") or []:
            pos = first_index(body, cand.get("any_of") or [])
            if pos is None:
                continue
            if earliest_pos is None or pos < earliest_pos:
                earliest_pos = pos
                earliest_priority = bool(cand.get("priority"))
        if earliest_pos is None:
            # Nothing to order — fail closed when a priority check is present.
            return False
        return bool(earliest_priority)

    raise ValueError(f"unknown check kind: {kind!r}")


def score_arm(text: str, checks: list[dict]) -> dict:
    results = []
    for c in checks:
        ok = check_passes(text, c)
        results.append({"id": c["id"], "pass": ok, "description": c["description"]})
    passed = sum(1 for r in results if r["pass"])
    return {"passed": passed, "total": len(checks), "checks": results}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_json", type=Path, help="Path under runs/ or absolute")
    ap.add_argument("--write", action="store_true", help="Write scores back into the run JSON")
    args = ap.parse_args()

    run_path = args.run_json
    if not run_path.is_file():
        run_path = ROOT / "runs" / args.run_json
    run = json.loads(run_path.read_text())
    scenario_id = run["scenario_id"]
    rubric_path = ROOT / "scenarios" / scenario_id / "rubric.json"
    if not rubric_path.is_file():
        matches = list((ROOT / "scenarios").glob(f"{scenario_id}*/rubric.json"))
        if len(matches) != 1:
            print(f"rubric not found for scenario_id={scenario_id!r}", file=sys.stderr)
            return 2
        rubric_path = matches[0]
        scenario_id = rubric_path.parent.name
    rubric = json.loads(rubric_path.read_text())
    checks = rubric["checks"]

    scores = {}
    for arm_id, arm in run.get("arms", {}).items():
        text = arm.get("text") or ""
        scores[arm_id] = score_arm(text, checks)
    run["scores"] = scores
    # ranking by passed, then shorter text as weak tie-break (not quality)
    ranking = sorted(
        scores.items(),
        key=lambda kv: (-kv[1]["passed"], len((run["arms"].get(kv[0]) or {}).get("text") or "")),
    )
    run["ranking"] = [arm_id for arm_id, _ in ranking]

    print(f"scenario: {scenario_id}")
    print(f"run: {run_path.name}")
    print(f"producer: {run.get('producer')}  model: {run.get('model')}")
    print()
    for arm_id, sc in scores.items():
        flags = " ".join(("✓" if c["pass"] else "✗") + c["id"] for c in sc["checks"])
        print(f"{arm_id}: {sc['passed']}/{sc['total']}  {flags}")
    print()
    print("ranking:", " > ".join(run["ranking"]))

    if args.write:
        run_path.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n")
        print(f"wrote scores into {run_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
