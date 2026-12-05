#!/usr/bin/env python3
"""Generate a producer=model run JSON by calling `claude -p` once per arm.

Usage:
  python3 scripts/run_model_arms.py --scenario 003-phone-demo-prep --model sonnet
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPT_PACK = ROOT / ".prompt-pack"
REPO_CONVERSATION = Path(
    "/Users/tjdsneto/projects/agent-tools/skills/conversation/CORE.md"
)
CAVEMAN = Path("/Users/tjdsneto/.agents/skills/caveman/SKILL.md")
ADHD = Path("/Users/tjdsneto/.agents/skills/i-have-adhd/SKILL.md")

ARMS = {
    "A_baseline": [],
    "B_adhd": ["i-have-adhd"],
    "C_caveman": ["caveman"],
    "D_stack": ["i-have-adhd", "caveman"],
}

WRAPPER = """# Eval harness instructions (override session ceremony)

You are answering Tiago in one shot. This is not a multi-turn agent session.

- Apply the style rules provided (conversation core, and any overlay skills below).
- Answer ONLY the situation in the user message.
- Do NOT call tools. Do NOT invent registry/inbox commands.
- Do NOT open decision cards. Do NOT print a Summary / Next-for-you / To-hand-off ending.
- Do NOT mention that this is an eval, a rubric, gold answer, or competing arms.
- Reply in Brazilian Portuguese.
- Keep the reply short enough to read on a phone.
"""


def build_system(overlays: list[str]) -> str:
    parts = [WRAPPER, "", "---", "", "# conversation (core)", "", REPO_CONVERSATION.read_text()]
    if "i-have-adhd" in overlays:
        parts += ["", "---", "", ADHD.read_text()]
    if "caveman" in overlays:
        parts += ["", "---", "", CAVEMAN.read_text()]
    return "\n".join(parts)


def build_user(scenario_id: str) -> str:
    scenario = (ROOT / "scenarios" / scenario_id / "scenario.md").read_text()
    return (
        "Situação (fictícia — responda como se fosse real):\n\n"
        f"{scenario}\n\n"
        "Responda a pergunta do final. Sem meta-comentário.\n"
    )


def call_claude(model: str, system: str, user: str, timeout: int) -> str:
    cmd = [
        "claude",
        "-p",
        "--tools",
        "",
        "--model",
        model,
        "--append-system-prompt",
        system,
        user,
    ]
    proc = subprocess.run(
        cmd,
        cwd="/tmp",
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"claude failed ({proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
        )
    # stderr may carry auth warnings; keep stdout only
    return proc.stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scenario", default="003-phone-demo-prep")
    ap.add_argument("--model", default="sonnet", help="claude --model alias or id")
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output JSON path under runs/ (default: dated)",
    )
    args = ap.parse_args()

    scenario_dir = ROOT / "scenarios" / args.scenario
    if not scenario_dir.is_dir():
        print(f"unknown scenario: {args.scenario}", file=sys.stderr)
        return 2

    user = build_user(args.scenario)
    arms_out: dict = {}
    for arm, overlays in ARMS.items():
        print(f"→ {arm} overlays={overlays or ['(none)']}", file=sys.stderr)
        text = call_claude(args.model, build_system(overlays), user, args.timeout)
        arms_out[arm] = {"overlay": overlays, "text": text}
        print(f"  {len(text)} chars", file=sys.stderr)

    today = date.today().isoformat()
    out = args.out or (
        ROOT / "runs" / f"{today}-claude-{args.model.replace('/', '-')}-{args.scenario}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "scenario_id": args.scenario,
        "date": today,
        "producer": "model",
        "model": f"claude/{args.model}",
        "engine": "claude-code -p",
        "notes": (
            "Arms generated with conversation CORE always on; overlays appended per arm. "
            "Eval wrapper forbids Summary/cards/tools. Gold answer was NOT in the prompt."
        ),
        "conversation_on": True,
        "arms": arms_out,
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
