#!/usr/bin/env python3
"""Generate a producer=model run JSON for one scenario × four overlay arms.

Providers:
  openai    — OpenAI Chat Completions (personal key from 1Password)
  deepseek  — DeepSeek Chat Completions (personal key from 1Password)
  claude    — `claude -p` (Claude Code / work plan — prefer not for personal evals)

Usage:
  python3 scripts/run_model_arms.py --provider openai --scenario 003-phone-demo-prep
  python3 scripts/run_model_arms.py --provider deepseek --model deepseek-chat --scenario 001-grandma-wifi
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_CONVERSATION = Path(
    "/Users/tjdsneto/projects/agent-tools/skills/talk/conversation/CORE.md"
)
CAVEMAN = Path("/Users/tjdsneto/.agents/skills/caveman/SKILL.md")
ADHD = Path("/Users/tjdsneto/.agents/skills/i-have-adhd/SKILL.md")

ARMS = {
    "A_baseline": [],
    "B_adhd": ["i-have-adhd"],
    "C_caveman": ["caveman"],
    "D_stack": ["i-have-adhd", "caveman"],
}

# Keys pulled at runtime; never print. Prefer opc (cached) then op.
OP_REFS = {
    "openai": "op://Private/isepqrodrnrf44osuqp2s52wda/credential",
    "deepseek": "op://Private/5xxm75ymm3vpaioblqrfjx2ipu/credential",
}

PROVIDERS = {
    "openai": {
        "url": "https://api.openai.com/v1/chat/completions",
        "default_model": "gpt-4.1",
        "label": "openai",
    },
    "deepseek": {
        "url": "https://api.deepseek.com/chat/completions",
        "default_model": "deepseek-chat",
        "label": "deepseek",
    },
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


def read_secret(ref: str) -> str:
    for bin_name in ("opc", "op"):
        try:
            proc = subprocess.run(
                [bin_name, "read", ref, "--account", "my.1password.com"],
                capture_output=True,
                text=True,
                timeout=90,
            )
        except FileNotFoundError:
            continue
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
        err = (proc.stderr or "").strip()[:160]
        last_err = f"{bin_name} rc={proc.returncode}: {err}"
    raise RuntimeError(f"could not read secret: {last_err}")


def call_openai_compatible(
    *,
    url: str,
    api_key: str,
    model: str,
    system: str,
    user: str,
    timeout: int,
) -> str:
    body = json.dumps(
        {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.3,
        }
    ).encode()
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"HTTP {e.code} from {url}: {detail}") from e
    try:
        return data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        raise RuntimeError(f"unexpected response shape: {list(data)[:8]}") from e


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
    return proc.stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scenario", default="003-phone-demo-prep")
    ap.add_argument(
        "--provider",
        choices=["openai", "deepseek", "claude"],
        default="openai",
        help="API provider (default openai for personal evals)",
    )
    ap.add_argument(
        "--model",
        default=None,
        help="Model id (defaults per provider). For claude: sonnet/haiku alias.",
    )
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    scenario_dir = ROOT / "scenarios" / args.scenario
    if not scenario_dir.is_dir():
        print(f"unknown scenario: {args.scenario}", file=sys.stderr)
        return 2

    user = build_user(args.scenario)
    arms_out: dict = {}

    if args.provider == "claude":
        model = args.model or "sonnet"
        engine = "claude-code -p"
        model_label = f"claude/{model}"
        file_tag = f"claude-{model.replace('/', '-')}"

        def call(system: str) -> str:
            return call_claude(model, system, user, args.timeout)

    else:
        cfg = PROVIDERS[args.provider]
        model = args.model or cfg["default_model"]
        engine = f"{args.provider} chat.completions"
        model_label = f"{cfg['label']}/{model}"
        file_tag = f"{args.provider}-{model.replace('/', '-')}"
        # Fetch key once per run; never print.
        api_key = read_secret(OP_REFS[args.provider])

        def call(system: str) -> str:
            return call_openai_compatible(
                url=cfg["url"],
                api_key=api_key,
                model=model,
                system=system,
                user=user,
                timeout=args.timeout,
            )

    for arm, overlays in ARMS.items():
        print(f"→ {arm} overlays={overlays or ['(none)']}", file=sys.stderr)
        text = call(build_system(overlays))
        arms_out[arm] = {"overlay": overlays, "text": text}
        print(f"  {len(text)} chars", file=sys.stderr)

    today = date.today().isoformat()
    out = args.out or (
        ROOT / "runs" / f"{today}-{file_tag}-{args.scenario}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "scenario_id": args.scenario,
        "date": today,
        "producer": "model",
        "model": model_label,
        "engine": engine,
        "notes": (
            "Arms generated with conversation CORE always on; overlays appended per arm. "
            "Eval wrapper forbids Summary/cards/tools. Gold answer was NOT in the prompt. "
            "Personal evals prefer openai/deepseek (not Claude Code work plan)."
        ),
        "conversation_on": True,
        "arms": arms_out,
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
