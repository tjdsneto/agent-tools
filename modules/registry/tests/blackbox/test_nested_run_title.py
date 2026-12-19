"""E-2: a nested session inside an Ana run does not take the run's board title."""
import json
from pathlib import Path


def _write_run_meta(run_dir: Path, *, engine: str, agent: str = "worker", items=None, session_id: str = "S"):
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "meta.json").write_text(
        json.dumps({
            "engine": engine,
            "agent": agent,
            "items": items if items is not None else ["0001"],
            "sessionId": session_id,
        }),
        encoding="utf-8",
    )


def _title(box, session_id: str) -> str | None:
    active = box.agt_json("registry", "list", "--json")["active"]
    row = next(s for s in active if s["session_id"] == session_id)
    return row.get("title")


def test_nested_session_does_not_take_run_board_title(box):
    """E-2 (covers R-1, R-2, R-3, R-4)."""
    ws = str(box.root)
    run_title = "worker · 0001"
    cursor_run = box.root / "run-cursor"
    claude_run = box.root / "run-claude"
    _write_run_meta(cursor_run, engine="cursor")
    _write_run_meta(claude_run, engine="claude")

    base = {
        **box.env,
        "AGENT_REGISTRY_TITLE": run_title,
        "ANA_SESSION_ID": "S",
    }

    # (a) nested Claude inside a Cursor run: not the run's board title
    nested_id = "nested-claude-a"
    r_a = box.hook(
        "claude", "ensure",
        {"session_id": nested_id, "cwd": ws, "session_title": "Nested payload title"},
        env={**base, "ANA_RUN_DIR": str(cursor_run)},
    )
    assert r_a.returncode == 0, r_a.stderr
    assert _title(box, nested_id) != run_title
    assert _title(box, nested_id) == "Nested payload title"

    # (b) Cursor run's own chat keeps the board title
    cursor_id = "cursor-own-chat"
    r_b = box.hook(
        "cursor", "ensure",
        {
            "conversation_id": cursor_id,
            "workspace_roots": [ws],
            "hook_event_name": "sessionStart",
        },
        env={**base, "ANA_RUN_DIR": str(cursor_run)},
    )
    assert r_b.returncode == 0, r_b.stderr
    assert _title(box, cursor_id) == run_title

    # (c) Claude run's own session id S keeps the board title
    r_c = box.hook(
        "claude", "ensure",
        {"session_id": "S", "cwd": ws, "session_title": "Generated claude title"},
        env={**base, "ANA_RUN_DIR": str(claude_run)},
    )
    assert r_c.returncode == 0, r_c.stderr
    assert _title(box, "S") == run_title

    # (d) helper-set title inside a run still wins
    helper_id = "nested-claude-helper"
    r_d = box.hook(
        "claude", "ensure",
        {"session_id": helper_id, "cwd": ws, "session_title": "Should not win"},
        env={
            **base,
            "ANA_RUN_DIR": str(cursor_run),
            "AGENT_REGISTRY_TITLE": "Extracting learnings",
        },
    )
    assert r_d.returncode == 0, r_d.stderr
    assert _title(box, helper_id) == "Extracting learnings"

    # (e) case (a) with no ANA_RUN_DIR: env title still wins, as now
    no_run_id = "nested-claude-e"
    r_e = box.hook(
        "claude", "ensure",
        {"session_id": no_run_id, "cwd": ws, "session_title": "Nested payload title"},
        env={**base},
    )
    assert r_e.returncode == 0, r_e.stderr
    assert _title(box, no_run_id) == run_title
