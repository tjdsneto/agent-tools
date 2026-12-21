"""agt registry fork: hand a thread to a new session that Tiago can see."""
from __future__ import annotations

import json
import os
import subprocess
import urllib.parse
from collections.abc import Callable, Mapping, Sequence

from agent_registry import topics

BACKENDS = ("cursor", "herdr", "none")
HERDR_KINDS = ("claude", "codex")
ANA_RUN_MARKERS = (
    "AGENT_REGISTRY_TITLE",
    "ANA_RUN_DIR",
    "ANA_SESSION_ID",
    "ANA_RUN_PID",
)

Runner = Callable[..., subprocess.CompletedProcess]


def launch_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """Copy of the environment with Ana run markers removed.

    A forked Cursor IDE chat or Herdr pane must not inherit the parent run's
    board title or run folder. The markers stay in this process so the run
    itself keeps registering under its own title.
    """
    env = dict(os.environ if base is None else base)
    for key in ANA_RUN_MARKERS:
        env.pop(key, None)
    return env


def _run(cmd: Sequence[str], env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            list(cmd),
            capture_output=True,
            text=True,
            timeout=60,
            env=dict(env) if env is not None else launch_env(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        reason = f"{cmd[0]}: {exc.strerror or exc}" if isinstance(exc, OSError) else f"{cmd[0]}: timed out"
        return subprocess.CompletedProcess(list(cmd), 127, stdout="", stderr=reason)


def _in_cursor(env: Mapping[str, str]) -> bool:
    return bool(
        env.get("CURSOR_AGENT")
        or env.get("CURSOR_CONVERSATION_ID")
        or env.get("CURSOR_LAYOUT")
        or env.get("CURSOR_AGENT_STORE_FILES_DIR")
    )


def default_backend(env: Mapping[str, str] = os.environ) -> str:
    """Pick a launch path from where this session is running.

    Order: explicit override, Herdr, Cursor/Agents window, else none (print the
    prompt — Antigravity, bare shells, and other hosts while those launchers are
    still being tried).
    """
    override = env.get("AGENT_REGISTRY_FORK_BACKEND")
    if override in BACKENDS:
        return override
    if env.get("HERDR_ENV") == "1":
        return "herdr"
    if _in_cursor(env):
        return "cursor"
    return "none"


def child_prompt(topic_id: str, brief: str) -> str:
    return f"Read {brief}, run agt registry intent --adopt {topic_id}, then continue."


def cursor_url(prompt: str) -> str:
    """Prefill a new Cursor Agents / Grok Build chat (not Claude Code).

    `cursor agent create-chat` only makes an empty chat. The deeplink is what
    sets pendingPrompt; classic Cursor may show a Create Chat confirm first.
    """
    query = urllib.parse.urlencode({"text": prompt, "mode": "agent"}, quote_via=urllib.parse.quote)
    return f"cursor://anysphere.cursor-deeplink/prompt?{query}"


def launch_cursor(directory: str, prompt: str, run: Runner) -> dict:
    # Agents window first so the deeplink lands where Tiago expects forks now.
    env = launch_env()
    run(["cursor", "--glass", directory], env)
    opened = run(["open", cursor_url(prompt)], env)
    return {"launched": opened.returncode == 0}


def _pane_id(stdout: str) -> str | None:
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return None
    pane = (data.get("result") or {}).get("pane") if isinstance(data, dict) else None
    if isinstance(pane, dict):
        pane = pane.get("id") or pane.get("pane_id")
    return pane if isinstance(pane, str) and pane else None


def launch_herdr(directory: str, prompt: str, engine: str, name: str, run: Runner) -> dict:
    env = launch_env()
    split = run(
        ["herdr", "pane", "split", "--current", "--direction", "right", "--cwd", directory, "--no-focus"],
        env,
    )
    if split.returncode != 0:
        return {"launched": False, "error": split.stderr.strip() or "herdr pane split failed"}
    pane = _pane_id(split.stdout)
    if not pane:
        return {"launched": False, "error": "herdr pane split returned no pane id"}
    started = run(["herdr", "agent", "start", name, "--kind", engine, "--pane", pane], env)
    if started.returncode != 0:
        return {"launched": False, "pane": pane, "error": started.stderr.strip() or "herdr agent start failed"}
    sent = run(["herdr", "agent", "prompt", name, prompt], env)
    if sent.returncode != 0:
        return {
            "launched": False, "pane": pane, "agent": name,
            "error": sent.stderr.strip() or "herdr agent prompt failed",
        }
    return {"launched": True, "pane": pane, "agent": name}


def fork(
    agent_type: str,
    session_id: str,
    title: str,
    *,
    mode: str,
    brief_text: str,
    backend: str | None = None,
    directory: str | None = None,
    run: Runner = _run,
) -> dict:
    backend = backend or default_backend()
    if backend not in BACKENDS:
        raise topics.TopicUsageError(f"backend must be one of {', '.join(BACKENDS)}")
    event = topics.record_fork(agent_type, session_id, title, mode=mode, backend=backend, brief_text=brief_text)
    tid = event["topic"]["id"]
    prompt = child_prompt(tid, event["brief"])
    directory = directory or os.getcwd()
    result = {"topic": event["topic"], "brief": event["brief"], "backend": backend, "prompt": prompt, "launched": False}
    if backend == "cursor":
        result.update(launch_cursor(directory, prompt, run))
    elif backend == "herdr":
        engine = agent_type if agent_type in HERDR_KINDS else "claude"
        result.update(launch_herdr(directory, prompt, engine, f"fork-{tid}", run))
    return result
