"""Read a Cursor chat's parent link from its on-disk store.

Headless Cursor subagent hooks do not carry a parent id. The child's
``store.db`` meta blob does: ``subagentInfo.parentAgentId``. The registry
uses that so a child can nest under its parent and end with it.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path


def chats_root() -> Path:
    override = (os.environ.get("CURSOR_CHATS_DIR") or "").strip()
    if override:
        return Path(override)
    return Path.home() / ".cursor" / "chats"


def chat_directory(session_id: str) -> str | None:
    """Workspace path recorded in the chat's meta.json, or None."""
    sid = (session_id or "").strip()
    if not sid:
        return None
    root = chats_root()
    if not root.is_dir():
        return None
    try:
        matches = list(root.glob(f"*/{sid}/meta.json"))
    except OSError:
        return None
    for meta in matches:
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        cwd = data.get("cwd")
        if isinstance(cwd, str) and cwd.strip():
            return cwd.strip()
    return None


def parent_agent_id(session_id: str) -> str | None:
    """Parent conversation id for a Cursor subagent chat, or None."""
    sid = (session_id or "").strip()
    if not sid:
        return None
    root = chats_root()
    if not root.is_dir():
        return None
    try:
        matches = list(root.glob(f"*/{sid}/store.db"))
    except OSError:
        return None
    for db in matches:
        parent = _parent_from_store(db, sid)
        if parent:
            return parent
    return None


def _parent_from_store(db: Path, session_id: str) -> str | None:
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        return None
    try:
        row = con.execute("SELECT value FROM meta WHERE key = '0'").fetchone()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if not row or row[0] is None:
        return None
    data = _decode_meta(row[0])
    if not isinstance(data, dict):
        return None
    info = data.get("subagentInfo")
    if not isinstance(info, dict):
        return None
    parent = info.get("parentAgentId") or info.get("rootParentAgentId")
    if not isinstance(parent, str):
        return None
    parent = parent.strip()
    if not parent or parent == session_id:
        return None
    return parent


def _decode_meta(raw: object) -> object:
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    try:
        return json.loads(bytes.fromhex(text).decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
