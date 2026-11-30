"""Leveled application log next to the registry data.

Lines are JSON objects with at least ``ts``, ``level``, and ``msg``. Fail-open:
a write error never raises to the caller.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_registry import store

LEVELS = {"debug": 10, "info": 20, "warning": 30, "error": 40}
DEFAULT_LEVEL = "debug"
LEVEL_NAMES = frozenset(LEVELS)


def log_path() -> Path:
    override = os.environ.get("AGENT_REGISTRY_LOG_PATH")
    if override:
        return Path(override)
    return store.registry_path().parent / "agent-registry.log"


def configured_level() -> str:
    raw = (os.environ.get("AGENT_REGISTRY_LOG_LEVEL") or DEFAULT_LEVEL).strip().lower()
    return raw if raw in LEVELS else DEFAULT_LEVEL


def _level_rank(name: str) -> int:
    return LEVELS.get(name.strip().lower(), LEVELS[DEFAULT_LEVEL])


def write(level: str, msg: str, **fields: Any) -> None:
    """Append one JSON line when ``level`` meets ``AGENT_REGISTRY_LOG_LEVEL``."""
    try:
        name = (level or "").strip().lower()
        if name not in LEVELS:
            name = "info"
        if _level_rank(name) < _level_rank(configured_level()):
            return
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        row: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": name,
            "msg": str(msg),
        }
        for key, value in fields.items():
            if value is None:
                continue
            text = value if isinstance(value, (int, float, bool)) else str(value).strip()
            if text == "" and not isinstance(value, (int, float, bool)):
                continue
            row[key] = text
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        return
