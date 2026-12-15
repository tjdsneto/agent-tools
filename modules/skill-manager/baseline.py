#!/usr/bin/env python3
"""Baseline run for a scaffold skill: does the current model do the task without it?

A scaffold skill exists because a model once failed a task without it. Its
case lives in data/baselines/<name>.json: the task, why the skill exists, and
the checks that say the task went right. `run` gives the same task to Claude
Code twice, in an empty folder with no user settings (so no installed plugins,
no personal skills, no hooks): once with only this skill added, once without
it. Both runs get the same checks. When the run without the skill passes, the
skill is a candidate to retire. The README section "Baseline de descarte" is
the format.

Usage:
  python3 baseline.py run <skill> [--model M] [--repeat N] [--record]
  python3 baseline.py list
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = HERE / "data" / "baselines"
INVENTORY = HERE / "out" / "inventory.json"
PLUGIN = "baseline"
CHECKS = ("no_tools", "final_matches", "final_not_matches")
VERDICTS = {
    "retire-candidate": "Sem a skill, o modelo passou em todas as rodadas: a skill pode sair.",
    "still-needed": "Com a skill passou, sem ela falhou em todas: a skill ainda é necessária.",
    "weak-case": "Com a skill falhou pelo menos uma vez: o caso não mostra o que a skill corrige. Ajuste o caso antes de confiar nele.",
    "mixed": "Sem a skill passou em parte das rodadas: rode de novo com mais --repeat antes de decidir.",
}


class BaselineError(Exception):
    """A case file is invalid, or a run could not be trusted."""


def load_case(name: str, cases: Path = CASES) -> dict:
    """Read and check data/baselines/<name>.json. Raises BaselineError listing every problem."""
    path = cases / f"{name}.json"
    if not path.is_file():
        raise BaselineError(f"no baseline case for {name!r}: {path} does not exist")
    try:
        case = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BaselineError(f"{path}: {exc}") from exc
    problems = []
    if not isinstance(case, dict):
        raise BaselineError(f"{path}: the case must be a JSON object")
    if case.get("skill") != name:
        problems.append(f"skill must be {name!r} (the file name), got {case.get('skill')!r}")
    for key in ("task", "why"):
        if not isinstance(case.get(key), str) or not case[key].strip():
            problems.append(f"{key} must be a non-empty string")
    checks = case.get("pass")
    if not isinstance(checks, dict) or not checks:
        problems.append("pass must be an object with at least one check")
        checks = {}
    for key, value in checks.items():
        if key not in CHECKS:
            problems.append(f"pass.{key} is not a known check (known: {', '.join(CHECKS)})")
        elif key == "no_tools":
            if not isinstance(value, list) or not value or not all(isinstance(t, str) and t for t in value):
                problems.append("pass.no_tools must be a non-empty list of tool names")
        else:
            if not isinstance(value, str) or not value:
                problems.append(f"pass.{key} must be a regular expression string")
            else:
                try:
                    re.compile(value)
                except re.error as exc:
                    problems.append(f"pass.{key} is not a valid regular expression: {exc}")
    files = case.get("files", {})
    if not isinstance(files, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
        problems.append("files must map a relative path to its text")
    elif any(Path(k).is_absolute() or ".." in Path(k).parts for k in files):
        problems.append("files paths must be relative and stay inside the folder")
    if "source" in case and not isinstance(case["source"], str):
        problems.append("source must be a path to the skill folder")
    if not isinstance(case.get("runs", []), list):
        problems.append("runs must be a list")
    if problems:
        raise BaselineError(f"{path}:\n  - " + "\n  - ".join(problems))
    case["_path"] = str(path)
    return case


def skill_dir(case: dict, inventory: Path = INVENTORY) -> Path:
    """The skill's folder: the case's `source` when set, else the first inventory path that exists."""
    if case.get("source"):
        folder = Path(os.path.expanduser(case["source"]))
        if not (folder / "SKILL.md").is_file():
            raise BaselineError(f"source {folder} has no SKILL.md")
        return folder
    if not inventory.is_file():
        raise BaselineError(f"{inventory} is missing: run regenerate.sh, or set source in the case")
    data = json.loads(inventory.read_text(encoding="utf-8"))
    for skill in data.get("skills", []):
        if skill.get("name") != case["skill"]:
            continue
        for occurrence in skill.get("occurrences", []):
            path = Path(occurrence.get("path") or "")
            if path.name == "SKILL.md" and path.is_file():
                return path.parent
    raise BaselineError(f"{case['skill']!r} is not in the inventory with a SKILL.md on disk; set source in the case")


def make_plugin(folder: Path, root: Path) -> Path:
    """A throwaway plugin holding only this skill, so the run with it differs by this skill alone."""
    plugin = root / "plugin"
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": PLUGIN, "version": "0.0.0", "description": "one skill under a baseline test"}) + "\n",
        encoding="utf-8",
    )
    shutil.copytree(folder, plugin / "skills" / folder.name, symlinks=False)
    return plugin


def command(claude: str, model: str | None, plugin: Path | None) -> list[str]:
    """No user settings: no installed plugins, no personal skills, no hooks. The task goes on stdin."""
    cmd = [
        claude, "-p",
        "--setting-sources", "project",
        "--no-session-persistence",
        "--output-format", "stream-json",
        "--verbose",
    ]
    if model:
        cmd += ["--model", model]
    if plugin is not None:
        cmd += ["--plugin-dir", str(plugin)]
    return cmd


def parse_stream(text: str) -> dict:
    """Pick what the checks need out of Claude Code's stream-json output."""
    parsed = {"skills": None, "model": None, "version": None, "tools": [], "skill_calls": [],
              "result": "", "is_error": None, "cost_usd": None}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            parsed["skills"] = list(event.get("skills") or [])
            parsed["model"] = event.get("model")
            parsed["version"] = event.get("claude_code_version")
        elif kind == "assistant":
            for block in (event.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    parsed["tools"].append(block.get("name"))
                    if block.get("name") == "Skill":
                        parsed["skill_calls"].append((block.get("input") or {}).get("skill"))
        elif kind == "result":
            parsed["result"] = event.get("result") or ""
            parsed["is_error"] = bool(event.get("is_error"))
            parsed["cost_usd"] = event.get("total_cost_usd")
    return parsed


def evaluate(checks: dict, parsed: dict) -> tuple[bool, list[str]]:
    """Run the case's checks on one run. Returns (passed, the checks that failed)."""
    failed = []
    used = [t for t in checks.get("no_tools", []) if t in parsed["tools"]]
    if used:
        failed.append(f"called {', '.join(used)}")
    if "final_matches" in checks and not re.search(checks["final_matches"], parsed["result"]):
        failed.append(f"final answer does not match {checks['final_matches']!r}")
    if "final_not_matches" in checks and re.search(checks["final_not_matches"], parsed["result"]):
        failed.append(f"final answer matches {checks['final_not_matches']!r}")
    return not failed, failed


def isolation_problem(arm: str, name: str, skills: list | None) -> str | None:
    """Confirm, from the run's own init event, that the skill was present only in the `with` run."""
    if skills is None:
        return "the run printed no init event, so the skill list cannot be checked"
    present = [s for s in skills if s == name or s.endswith(":" + name)]
    if arm == "with" and f"{PLUGIN}:{name}" not in skills:
        return f"{PLUGIN}:{name} is missing from the run's skills"
    if arm == "without" and present:
        return f"the run without the skill still lists {', '.join(present)}"
    return None


def run_arm(case: dict, arm: str, claude: str, model: str | None, folder: Path,
            timeout: int, keep: bool = False) -> dict:
    root = Path(tempfile.mkdtemp(prefix=f"skill-baseline-{case['skill']}-"))
    work = root / "work"
    work.mkdir()
    for rel, text in case.get("files", {}).items():
        target = work / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    plugin = make_plugin(folder, root) if arm == "with" else None
    try:
        proc = subprocess.run(command(claude, model, plugin), input=case["task"], cwd=work,
                              capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise BaselineError(f"{arm} run timed out after {timeout}s") from exc
    finally:
        if not keep:
            shutil.rmtree(root, ignore_errors=True)
    parsed = parse_stream(proc.stdout)
    if proc.returncode != 0 or parsed["is_error"]:
        tail = (proc.stderr or parsed["result"] or "").strip()[-400:]
        raise BaselineError(f"{arm} run failed (exit {proc.returncode}): {tail}")
    problem = isolation_problem(arm, case["skill"], parsed["skills"])
    if problem:
        raise BaselineError(f"isolation failed in the {arm} run: {problem}")
    passed, failed = evaluate(case["pass"], parsed)
    return {
        "arm": arm,
        "passed": passed,
        "failed": failed,
        "tools": parsed["tools"],
        "skill_called": any(c and c.endswith(case["skill"]) for c in parsed["skill_calls"]),
        "model": parsed["model"],
        "claude": parsed["version"],
        "cost_usd": parsed["cost_usd"],
        "final": parsed["result"][:600],
        "kept": str(root) if keep else None,
    }


def verdict(with_runs: list[dict], without_runs: list[dict]) -> str:
    if without_runs and all(r["passed"] for r in without_runs):
        return "retire-candidate"
    if not with_runs or not all(r["passed"] for r in with_runs):
        return "weak-case"
    if not any(r["passed"] for r in without_runs):
        return "still-needed"
    return "mixed"


def score(runs: list[dict]) -> str:
    return f"{sum(r['passed'] for r in runs)}/{len(runs)}"


def run(name: str, model: str | None = None, repeat: int = 1, record: bool = False,
        claude: str | None = None, timeout: int = 600, keep: bool = False,
        cases: Path = CASES, inventory: Path = INVENTORY) -> dict:
    case = load_case(name, cases)
    folder = skill_dir(case, inventory)
    claude = claude or os.environ.get("SKILL_BASELINE_CLAUDE") or "claude"
    with_runs, without_runs = [], []
    for _ in range(repeat):
        with_runs.append(run_arm(case, "with", claude, model, folder, timeout, keep))
        without_runs.append(run_arm(case, "without", claude, model, folder, timeout, keep))
    costs = [r["cost_usd"] for r in with_runs + without_runs if isinstance(r["cost_usd"], (int, float))]
    outcome = verdict(with_runs, without_runs)
    report = {
        "skill": name,
        "date": date.today().isoformat(),
        "model": with_runs[0]["model"],
        "claude": with_runs[0]["claude"],
        "repeat": repeat,
        "with": score(with_runs),
        "without": score(without_runs),
        "verdict": outcome,
        "meaning": VERDICTS[outcome],
        "cost_usd": round(sum(costs), 4) if costs else None,
        "runs": with_runs + without_runs,
    }
    if record:
        path = Path(case["_path"])
        stored = json.loads(path.read_text(encoding="utf-8"))
        stored.setdefault("runs", []).append({k: report[k] for k in
                                              ("date", "model", "claude", "repeat", "with", "without", "verdict", "cost_usd")})
        path.write_text(json.dumps(stored, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def list_cases(cases: Path = CASES) -> list[dict]:
    rows = []
    for path in sorted(cases.glob("*.json")):
        try:
            case = load_case(path.stem, cases)
        except BaselineError as exc:
            rows.append({"skill": path.stem, "error": str(exc)})
            continue
        last = (case.get("runs") or [None])[-1]
        rows.append({"skill": path.stem, "last": last})
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Baseline run for scaffold skills.")
    sub = parser.add_subparsers(dest="verb", required=True)
    p_run = sub.add_parser("run", help="run a skill's case with and without the skill")
    p_run.add_argument("skill")
    p_run.add_argument("--model", help="model alias or id; default: Claude Code's default model")
    p_run.add_argument("--repeat", type=int, default=1, help="rounds of the pair (default 1)")
    p_run.add_argument("--record", action="store_true", help="append the result to the case's runs")
    p_run.add_argument("--timeout", type=int, default=600, help="seconds per run (default 600)")
    p_run.add_argument("--keep", action="store_true", help="keep the temporary folders for a look")
    p_run.add_argument("--claude", help="the claude binary (default: $SKILL_BASELINE_CLAUDE or claude)")
    sub.add_parser("list", help="list the cases and their last recorded run")
    args = parser.parse_args(argv)
    try:
        if args.verb == "list":
            print(json.dumps(list_cases(), ensure_ascii=False, indent=2))
            return 0
        if args.repeat < 1:
            raise BaselineError("--repeat must be at least 1")
        report = run(args.skill, args.model, args.repeat, args.record, args.claude, args.timeout, args.keep)
    except BaselineError as exc:
        print(f"baseline: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
