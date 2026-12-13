from __future__ import annotations

import os
import plistlib
from pathlib import Path

from agent_inbox.constants import HTTP_PORT


def ui_origin() -> str:
    """Use the shell override, the installed UI origin, or loopback."""
    configured = os.environ.get("INBOX_UI_ORIGIN")
    if configured:
        return configured.rstrip("/")

    plist = Path.home() / "Library/LaunchAgents/com.tjdsneto.agent-inbox.plist"
    try:
        with plist.open("rb") as stream:
            configured = plistlib.load(stream)["EnvironmentVariables"]["INBOX_UI_ORIGIN"]
        if isinstance(configured, str) and configured:
            return configured.rstrip("/")
    except (OSError, ValueError, KeyError, TypeError, plistlib.InvalidFileException):
        pass
    return f"http://127.0.0.1:{HTTP_PORT}"


def entry_url(entry_id: str) -> str:
    return f"{ui_origin()}/e/{entry_id}"
