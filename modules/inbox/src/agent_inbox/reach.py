from __future__ import annotations

import json
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

HELD_PCT = 88


def _enabled_harnesses(manifest: dict, root) -> set[str]:
    """The harnesses the user config enables, read through ROOT/lib/user_config.py.

    A standalone copy without that file, or a config it cannot read, falls back to
    manifest.toml [enabled]."""
    from pathlib import Path
    fallback = set(manifest.get("enabled", {}).get("harnesses", []))
    lib = Path(root) / "lib" / "user_config.py"
    if not lib.is_file():
        return fallback
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("agent_tools_user_config", lib)
        user_config = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(user_config)
    except (OSError, ImportError, SyntaxError):
        return fallback
    try:
        cfg = user_config.load(user_config.config_path())
        return set(user_config.enabled_harnesses(manifest, cfg, Path.home()))
    except (user_config.ConfigError, OSError, RuntimeError):
        return fallback


# Harness → historical billing default, from agent-tools/manifest.toml (the canonical
# registry) with a fallback for a standalone copy of this module.
def _load_providers() -> dict[str, str]:
    try:
        import tomllib
        from pathlib import Path
        root = Path(__file__).resolve().parents[4]
        data = tomllib.loads((root / "manifest.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError, ImportError):
        return {}
    providers: dict[str, str] = {}
    enabled = _enabled_harnesses(data, root)
    for harness, spec in data.get("harness", {}).items():
        if harness not in enabled:
            continue
        for route in spec.get("engines", {}).values():
            if route.get("provider"):
                providers[harness] = route["provider"]
                break
    return providers


_DEFAULT_PROVIDERS = _load_providers() or {
    "claude": "anthropic",
    "codex": "openai",
    "cursor": "cursor-plan",
    "agy": "google",
    "dsh": "deepseek",
}


@dataclass(frozen=True)
class Reach:
    status: str  # live, resumable, held, unreachable
    agent_type: str | None = None
    reachable_at: str | None = None
    headless: bool = False


def _local_minute(epoch: int) -> str:
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%dT%H:%M:00")


def _limit_reset(view: dict, now: float) -> int | None:
    """Epoch of the registry's rate-limit reset for this session, while still ahead."""
    limit = view.get("limit")
    reset = limit.get("reset") if isinstance(limit, dict) else None
    if isinstance(reset, bool) or not isinstance(reset, int) or reset <= now:
        return None
    return reset


def resolve_provider(
    agent_type: str | None,
    provider: str | None = None,
    *,
    asker_engine: str | None = None,
) -> str | None:
    """Billing key for hold. Explicit provider wins; else harness/asker defaults."""
    if isinstance(provider, str) and provider.strip():
        return provider.strip()
    harness = agent_type or asker_engine
    if not isinstance(harness, str) or not harness.strip():
        return None
    return _DEFAULT_PROVIDERS.get(harness.strip())


def classify(
    view: dict | None,
    *,
    budget: tuple[int | None, str | None] | None,
    last: str | None,
    now: Callable[[], float] = time.time,
    deepseek_available: bool | None = None,
) -> Reach:
    if not view or not view.get("agent_type"):
        return Reach("unreachable")
    agent = view["agent_type"]
    provider = resolve_provider(agent, view.get("provider"))
    # Harness rules: Claude peer address, Cursor headless resume.
    if agent == "claude" and view.get("alive") and not view.get("peer_name"):
        return Reach("unreachable", agent)
    # Provider budget holds (not harness alone).
    if provider == "anthropic" and budget and budget[0] is not None and budget[0] >= HELD_PCT:
        return Reach("held", agent, reachable_at=budget[1])
    if provider == "deepseek" and deepseek_available is False:
        return Reach("held", agent)
    reset = _limit_reset(view, now()) if provider == "openai" else None
    if reset is not None:
        return Reach("held", agent, reachable_at=_local_minute(reset))
    # Sticky hold for providers without a re-polled account window here.
    if provider not in ("anthropic", "deepseek") and last == "held":
        return Reach("held", agent)
    if agent == "cursor":
        return Reach("resumable", agent, headless=True)
    if view.get("alive"):
        return Reach("live", agent)
    return Reach("resumable", agent)


def _run(argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, timeout=30)


def resolve(session_id: str) -> dict | None:
    proc = _run(["agt", "registry", "resolve", session_id])
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


BUDGET_TTL = 60.0
_budget_cache: tuple[float, tuple[int | None, str | None]] | None = None
_budget_lock = threading.Lock()
_deepseek_cache: tuple[float, bool | None] | None = None
_deepseek_lock = threading.Lock()


def parse_snapshot(text: str) -> tuple[int | None, str | None]:
    values = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    raw_pct = values.get("session_pct", "").strip()
    raw_reset = values.get("session_reset", "").strip()
    pct = int(raw_pct) if raw_pct.isdigit() else None
    when = _local_minute(int(raw_reset)) if raw_reset.isdigit() else None
    return pct, when


def claude_budget(now: Callable[[], float] = time.monotonic) -> tuple[int | None, str | None]:
    """Percent and local clock time, or (None, None) when the poll cannot be read.

    Each read launches a headless `claude -p /usage`, and the windows are account-wide,
    so one snapshot is shared by every entry for BUDGET_TTL seconds. The serve process is
    threaded: without a lock, concurrent delivery and answer paths stampede that binary and
    time out, which used to raise into the web answer POST and make the inbox look down.
    """
    global _budget_cache
    if _budget_cache and now() - _budget_cache[0] < BUDGET_TTL:
        return _budget_cache[1]
    with _budget_lock:
        if _budget_cache and now() - _budget_cache[0] < BUDGET_TTL:
            return _budget_cache[1]
        try:
            value = parse_snapshot(_run(["claude-budget", "snapshot"]).stdout)
        except (subprocess.TimeoutExpired, OSError):
            value = (None, None)
        _budget_cache = (now(), value)
        return value


def deepseek_budget(now: Callable[[], float] = time.monotonic) -> bool | None:
    """True/False from `agt budget available`, or None when unread/unknown."""
    global _deepseek_cache
    if _deepseek_cache and now() - _deepseek_cache[0] < BUDGET_TTL:
        return _deepseek_cache[1]
    with _deepseek_lock:
        if _deepseek_cache and now() - _deepseek_cache[0] < BUDGET_TTL:
            return _deepseek_cache[1]
        value: bool | None
        try:
            # Model id is ignored for deepseek; any non-empty slug satisfies the CLI.
            out = _run(
                ["agt", "budget", "available", "--engine", "deepseek", "--model", "deepseek"]
            ).stdout.strip()
        except (subprocess.TimeoutExpired, OSError):
            value = None
        else:
            if out == "available":
                value = True
            elif out == "unavailable":
                value = False
            else:
                value = None
        _deepseek_cache = (now(), value)
        return value


def for_entry(entry: dict) -> Reach:
    asker = entry.get("asker") or {}
    sid = asker.get("session_id")
    if not sid:
        return Reach("unreachable")
    view = resolve(sid)
    provider = resolve_provider(
        (view or {}).get("agent_type"),
        (view or {}).get("provider"),
        asker_engine=asker.get("engine"),
    )
    budget = claude_budget() if provider == "anthropic" else None
    deepseek_ok = deepseek_budget() if provider == "deepseek" else None
    last = None
    results = (entry.get("delivery") or {}).get("results") or []
    if results:
        last = results[-1].get("result")
    return classify(
        view, budget=budget, last=last, deepseek_available=deepseek_ok
    )


REGISTRY_BOARD = "http://127.0.0.1:8765"


def origin_session_id(entry: dict) -> str | None:
    asker = entry.get("asker") or {}
    return asker.get("session_id") or asker.get("origin_session_id") or (
        asker.get("ana_session_id") if asker.get("agent") else None
    )


def session_origins(entries: list[dict]) -> dict:
    """Resolve the distinct sessions on one page without using delivery routing."""
    ids = sorted({sid for entry in entries if (sid := origin_session_id(entry))})
    if not ids:
        return {}
    try:
        result = subprocess.run(
            ["agt", "registry", "session-origins", "--", *ids],
            capture_output=True, text=True, timeout=0.5, check=True,
        )
        payload = json.loads(result.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        return {}
    sessions = payload.get("sessions") if isinstance(payload, dict) else None
    return sessions if isinstance(sessions, dict) else {}
