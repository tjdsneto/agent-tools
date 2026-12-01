"""Offline: Antigravity hook fields map to ensure (conversationId → session, google provider)."""
import json


def test_agy_ensure_parses_conversation_fields(box):
    workspace = box.root / "agy-workspace"
    workspace.mkdir()
    payload = {
        "conversationId": "agy-conv-42",
        "workspacePaths": [str(workspace)],
        "parentConversationId": "agy-parent-1",
        "model": "gemini-3-flash",
    }
    r = box.hook("agy", "ensure", payload)
    assert r.returncode == 0, r.stderr
    active = box.agt_json("registry", "list", "--json")["active"]
    row = next(s for s in active if s["session_id"] == "agy-conv-42")
    assert row["agent_type"] == "agy"
    assert row["provider"] == "google"
    assert row["directory"] == str(workspace)
    assert row["parent_session_id"] == "agy-parent-1"
    assert row["model"] == "gemini-3-flash"


def test_agy_ping_heartbeats_after_ensure(box):
    workspace = str(box.root)
    ensure = box.hook(
        "agy",
        "ensure",
        {
            "conversationId": "agy-ping-1",
            "workspacePaths": [workspace],
        },
    )
    assert ensure.returncode == 0, ensure.stderr
    ping = box.hook(
        "agy",
        "ping",
        {
            "conversationId": "agy-ping-1",
            "workspacePaths": [workspace],
        },
    )
    assert ping.returncode == 0, ping.stderr
    active = box.agt_json("registry", "list", "--json")["active"]
    assert any(s["session_id"] == "agy-ping-1" and s["agent_type"] == "agy" for s in active)
