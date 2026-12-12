from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from agent_inbox import cli, improve, serve, store, web
from agent_inbox.errors import ConflictError
from agent_inbox.validate import validate_request

CHOICE = {
    "type": "choice",
    "options": [
        {"id": "approve", "label": "Approve", "recommended": True},
        {"id": "hold", "label": "Hold"},
    ],
}


@pytest.fixture
def http():
    import threading
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _get(base: str, path: str) -> tuple[int, str]:
    with urllib.request.urlopen(f"{base}{path}") as resp:
        return resp.status, resp.read().decode("utf-8")


def _post(base: str, path: str, body: str = "") -> tuple[int, str | None, str]:
    req = urllib.request.Request(f"{base}{path}", data=body.encode(), method="POST")
    try:
        with _OPENER.open(req) as resp:
            return resp.status, resp.headers.get("Location"), resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Location"), exc.read().decode("utf-8")


def _stub_launch(monkeypatch, *, alive: bool = True):
    launched: list[dict] = []

    def fake_start(entry_id: str, round_num: int, brief: str) -> dict:
        launched.append({"entry_id": entry_id, "round": round_num, "brief": brief})
        return {"round": round_num, "pid": 90000 + len(launched), "msg": "m", "out": "o", "err": "e", "started_at": "now"}

    monkeypatch.setattr("agent_inbox.improve.start_crafter", fake_start)
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: alive)
    monkeypatch.setattr("agent_inbox.reach.resolve", lambda sid: None)
    return launched


def test_update_accepts_post_and_json_flag(conn, monkeypatch, capsys):
    monkeypatch.setenv("AGENT_INBOX_DSN", conn.info.dsn)
    post = store.create_entry(
        conn, "post",
        validate_request({"title": "Nightly run", "summary": "Old summary", "detail": "Old detail"}, "post"),
        script="cron",
    )
    assert cli.main([
        "update", post["id"], "--json",
        json.dumps({"title": "Nightly run updated", "detail": "## Context\n\nPlain context."}),
    ]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["fields"] == ["detail", "title"]
    assert out["old"] == {"title": "Nightly run", "detail": "Old detail"}
    got = store.get_entry(conn, post["id"])
    assert got["title"] == "Nightly run updated"
    assert got["summary"] == "Old summary"
    assert got["updates"][0]["old"]["title"] == "Nightly run"

    # Read posts are updatable; archived posts are rejected.
    store.mark_read(conn, post["id"])
    store.update_entry(conn, post["id"], {"summary": "Clear summary"})
    store.archive(conn, post["id"])
    with pytest.raises(ConflictError):
        store.update_entry(conn, post["id"], {"summary": "Too late"})


def test_split_button_visibility_on_entries(conn, http):
    ask = store.create_entry(
        conn, "ask", validate_request({"title": "Which split?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    post = store.create_entry(
        conn, "post", validate_request({"title": "Nightly result"}, "post"),
        script="cron",
    )
    _, ask_html = _get(http, f"/e/{ask['id']}")
    assert 'class="improve-split"' in ask_html and "Improve with feedback…" in ask_html
    assert 'class="review improve-dialog"' in ask_html
    assert ask_html.index('class="improve-split"') < ask_html.index("data-dismiss")

    _, post_html = _get(http, f"/e/{post['id']}")
    assert 'class="improve-split"' in post_html and "Improve with feedback…" in post_html
    assert post_html.index('class="improve-split"') < post_html.index("data-dismiss")

    # Answered, withdrawn, and archived entries hide the split button.
    store.answer(conn, ask["id"], "approve", via="web")
    _, answered_html = _get(http, f"/e/{ask['id']}")
    assert 'class="improve-split"' not in answered_html

    ask2 = store.create_entry(
        conn, "ask", validate_request({"title": "Withdraw me?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-2",
    )
    store.withdraw(conn, ask2["id"])
    _, withdrawn_html = _get(http, f"/e/{ask2['id']}")
    assert 'class="improve-split"' not in withdrawn_html

    store.archive(conn, post["id"])
    _, archived_html = _get(http, f"/e/{post['id']}")
    assert 'class="improve-split"' not in archived_html


def test_improve_records_round_and_prevents_concurrent_run(conn, http, monkeypatch):
    ask = store.create_entry(
        conn, "ask", validate_request({"title": "Unclear?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    launched = _stub_launch(monkeypatch, alive=True)

    status, loc, _ = _post(http, f"/e/{ask['id']}/improve", "feedback=explain+the+lease+term")
    assert status == 303 and loc == f"/e/{ask['id']}"
    assert len(launched) == 1

    saved = store.get_entry(conn, ask["id"])
    assert saved["improve"]["status"] == "running"
    assert saved["improve"]["current_round"] == 1
    assert len(saved["improve"]["rounds"]) == 1
    assert saved["improve"]["rounds"][0]["round"] == 1
    assert saved["improve"]["rounds"][0]["feedback"] == "explain the lease term"
    assert saved["improve"]["rounds"][0]["status"] == "running"

    _, page = _get(http, f"/e/{ask['id']}")
    assert "Improving… (round 1)" in page

    # Second click while running does not record a second round or start another crafter.
    status2, _, page2 = _post(http, f"/e/{ask['id']}/improve", "feedback=again")
    assert status2 == 409
    assert "already improving" in page2
    assert len(launched) == 1
    assert len(store.get_entry(conn, ask["id"])["improve"]["rounds"]) == 1


def test_crafter_launch_args_and_session_brief(conn, http, monkeypatch, tmp_path):
    projects_dir = tmp_path / "claude-projects" / "-Users-me-proj"
    projects_dir.mkdir(parents=True)
    transcript = projects_dir / "sess-abc-123.jsonl"
    transcript.write_text(
        "\n".join([
            json.dumps({"type": "user", "message": {"content": "Help me split the queue worker safely."}}),
            json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "We found a race between step 1 and step 2."}]}}),
        ]) + "\n"
    )
    monkeypatch.setenv("AGENT_INBOX_CLAUDE_PROJECTS_DIR", str(tmp_path / "claude-projects"))
    monkeypatch.setattr("agent_inbox.improve.reach.resolve", lambda sid: {"agent_type": "claude", "directory": "/tmp/proj", "alive": False})
    monkeypatch.setattr("agent_inbox.topics.registry", lambda *a: "Intent: Queue safety")

    ask = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Approve split?",
            "summary": "Need lease.",
            "detail": "Old detail.",
            "control": CHOICE,
        }, "ask"),
        engine="claude", session_id="sess-abc-123",
    )
    store.add_followup(conn, ask["id"], "Why is the current lease broken?", via="web")
    store.add_reply(conn, ask["id"], "Because step 1 clears it.")
    # Simulate a prior control revision so revisions appear in the brief.
    store.revise(conn, ask["id"], CHOICE)

    launched = _stub_launch(monkeypatch, alive=True)
    _post(http, f"/e/{ask['id']}/improve", "feedback=add+a+diagram")
    brief = launched[0]["brief"]
    assert "Approve split?" in brief
    assert "Why is the current lease broken?" in brief
    assert "Because step 1 clears it." in brief
    assert "Round: 1" in brief or "Improve round: 1" in brief
    assert "add a diagram" in brief
    assert "Help me split the queue worker safely." in brief
    assert "We found a race between step 1 and step 2." in brief
    assert str(transcript) in brief
    assert "Intent: Queue safety" in brief
    assert "NEVER modify options or control" in brief

    argv = improve.crafter_argv(brief)
    assert "-p" in argv and brief in argv
    assert "--tools" in argv and argv[argv.index("--tools") + 1] == "Read,Bash,Skill"
    allowed = argv[argv.index("--allowedTools") + 1]
    assert "Read" in allowed
    assert "Bash(agt inbox get:*)" in allowed
    assert "Bash(agt inbox update:*)" in allowed
    assert "Bash(agt inbox followup:*)" in allowed
    assert "Write" not in allowed and "Edit" not in allowed
    assert "revise" not in allowed


def test_crafter_brief_recovers_ana_item_and_run_report(conn, http, monkeypatch, tmp_path):
    repo = tmp_path / "my-proj"
    (repo / ".ana" / "issues").mkdir(parents=True)
    (repo / ".ana" / "runs" / "20261212-100000-worker").mkdir(parents=True)
    (repo / ".ana" / "issues" / "0042-lease-fix.md").write_text("# 0042\n\nSummary: Fix worker lease crash.\n")
    (repo / ".ana" / "runs" / "20261212-100000-worker" / "report.md").write_text("Worker tested Postgres table creation.\n")

    monkeypatch.setenv("ANA_AGENT", "worker")
    monkeypatch.setenv("ANA_PROJECT", "my-proj")
    monkeypatch.setenv("ANA_RUN_DIR", str(repo / ".ana" / "runs" / "20261212-100000-worker"))
    ask = store.create_entry(
        conn, "ask",
        validate_request({"title": "Approve lease?", "control": CHOICE}, "ask"),
        script="autopilot", cwd=str(repo),
        asker_identity={
            "attended": False,
            "agent": "worker",
            "agent_project": "my-proj",
            "item": "0042",
            "run": "20261212-100000-worker",
        },
    )
    launched = _stub_launch(monkeypatch, alive=True)
    _post(http, f"/e/{ask['id']}/improve")
    brief = launched[0]["brief"]
    assert "Fix worker lease crash." in brief
    assert "Worker tested Postgres table creation." in brief
    assert "agt inbox followup" in brief
    assert "do NOT call" not in brief


def test_followup_waits_for_reply_then_restarts_and_finishes_round(conn, http, monkeypatch):
    ask = store.create_entry(
        conn, "ask",
        validate_request({"title": "Vague question?", "summary": "Short.", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    launched = _stub_launch(monkeypatch, alive=True)

    _post(http, f"/e/{ask['id']}/improve")
    assert len(launched) == 1

    # Round 1 crafter asks the original session via followup, then exits without updating.
    f = store.add_followup(conn, ask["id"], "What happened before this crash?", via="cli")
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ask["id"]) == "waiting"

    waiting = store.get_entry(conn, ask["id"])
    assert waiting["improve"]["status"] == "waiting"
    assert waiting["improve"]["rounds"][0]["status"] == "waiting"
    assert waiting["improve"]["rounds"][0]["followup_seq"] == f["seq"]
    _, page = _get(http, f"/e/{ask['id']}")
    assert "Improving… (round 1)" in page

    # Still waiting if no reply has arrived.
    assert improve.advance_entry(conn, ask["id"]) == "waiting"
    assert len(launched) == 1

    # Original session replies; sweep restarts the same round with the reply in the brief.
    r = store.add_reply(conn, ask["id"], "Worker 2 crashed after step 1.")
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: True)
    monkeypatch.setattr("agent_inbox.serve.refresh_reach", lambda c: [])
    monkeypatch.setattr("agent_inbox.notify.push_pending", lambda c: None)
    serve.sweep(conn)
    assert len(launched) == 2
    assert launched[1]["round"] == 1
    assert "Worker 2 crashed after step 1." in launched[1]["brief"]

    restarted = store.get_entry(conn, ask["id"])
    assert restarted["improve"]["status"] == "running"
    assert restarted["improve"]["rounds"][0]["reply_seq"] == r["seq"]

    # Crafter writes the rewritten entry and exits.
    store.update_entry(conn, ask["id"], {
        "title": "Clearer question?",
        "summary": "Plain summary.",
        "detail": "## Context\n\nWorker 2 crashed after step 1.",
    })
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ask["id"]) == "done"

    done = store.get_entry(conn, ask["id"])
    assert done["improve"]["status"] == "done"
    assert done["improve"]["rounds"][0]["status"] == "done"
    _, page_done = _get(http, f"/e/{ask['id']}")
    assert "Improving… (round 1)" not in page_done
    assert "Clearer question?" in page_done

    # Clicking Improve again starts round 2 with round-2 simplification guidance.
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: True)
    _post(http, f"/e/{ask['id']}/improve")
    assert len(launched) == 3
    assert launched[2]["round"] == 2
    assert "STILL NOT GOOD ENOUGH" in launched[2]["brief"]


def test_ana_ask_followup_and_script_ask_no_followup(conn, http, monkeypatch):
    ana_ask = store.create_entry(
        conn, "ask", validate_request({"title": "Ana ask?", "control": CHOICE}, "ask"),
        script="autopilot",
        asker_identity={"attended": False, "agent": "worker", "item": "0110"},
    )
    script_ask = store.create_entry(
        conn, "ask", validate_request({"title": "Cron ask?", "control": CHOICE}, "ask"),
        script="nightly-cron",
    )
    launched = _stub_launch(monkeypatch, alive=True)

    _post(http, f"/e/{script_ask['id']}/improve")
    assert "do NOT call `agt inbox followup`" in launched[0]["brief"]

    _post(http, f"/e/{ana_ask['id']}/improve")
    assert "do NOT call `agt inbox followup`" not in launched[1]["brief"]
    store.add_followup(conn, ana_ask["id"], "Missing item context?", via="cli")
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ana_ask["id"]) == "waiting"
    store.add_reply(conn, ana_ask["id"], "Here is the context.")
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: True)
    assert improve.advance_entry(conn, ana_ask["id"]) == "restarted"
    assert "Here is the context." in launched[2]["brief"]


def test_failed_crafter_allows_retry(conn, http, monkeypatch):
    ask = store.create_entry(
        conn, "ask", validate_request({"title": "Broken?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    launched = _stub_launch(monkeypatch, alive=False)
    _post(http, f"/e/{ask['id']}/improve")
    assert improve.advance_entry(conn, ask["id"]) == "failed"
    _, page = _get(http, f"/e/{ask['id']}")
    assert "Improve failed (round 1)" in page
    # Retry starts round 2.
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: True)
    status, _, _ = _post(http, f"/e/{ask['id']}/improve", "feedback=try+again")
    assert status == 303 and len(launched) == 2 and launched[1]["round"] == 2


def test_start_crafter_runs_real_subprocess_and_agt_update(conn, monkeypatch, tmp_path):
    import os
    import time

    ask = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Approve a separate lease for production picks?",
            "summary": "Workers need a lease.",
            "detail": "Step lease clears too early.",
            "control": CHOICE,
        }, "ask"),
        script="autopilot",
    )
    eid = ask["id"]
    updated_payload = json.dumps({
        "title": "Add one table so a crashed worker's video can be picked up again?",
        "summary": "In am-videos, a worker builds one video step by step. Adding one table keeps ownership across crashes.",
        "detail": "## Context\n\nEach step takes a short lock that clears when the step ends, so a crash between steps loses track of which worker owns the video.",
        "html": "<div>Today vs With table</div>",
    })
    fake_claude = tmp_path / "claude"
    fake_claude.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        f"agt inbox get {eid} >/dev/null\n"
        f"agt inbox update {eid} --json {json.dumps(updated_payload)} >/dev/null\n"
        'echo \'{"is_error": false, "result": "updated"}\'\n'
    )
    fake_claude.chmod(0o755)
    monkeypatch.setenv("AGENT_INBOX_CLAUDE", str(fake_claude))
    monkeypatch.setenv("AGENT_INBOX_DSN", conn.info.dsn)
    monkeypatch.setenv("TMPDIR", str(tmp_path))

    res = improve.request_improve(conn, eid)
    assert res["status"] == "running"
    deadline = time.monotonic() + 15
    status = None
    while time.monotonic() < deadline:
        status = improve.advance_entry(conn, eid)
        if status in ("done", "failed"):
            break
        time.sleep(0.1)
    assert status == "done"
    got = store.get_entry(conn, eid)
    assert got["title"] == "Add one table so a crashed worker's video can be picked up again?"
    assert got["control"] == CHOICE
    assert got["improve"]["status"] == "done"
    assert list(tmp_path.glob("agent-inbox/improve-*")) == []


def test_sweep_during_startup_does_not_fail_or_duplicate(conn, http, monkeypatch):
    from agent_inbox import db

    ask = store.create_entry(
        conn, "ask", validate_request({"title": "Slow context?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    launched = _stub_launch(monkeypatch, alive=True)
    saw_mid_sweep: list[str] = []
    real_recover = improve.recover_context

    def racing_recover(entry: dict) -> dict:
        with db.connect() as conn2:
            improve.sweep(conn2)
            mid = store.get_entry(conn2, ask["id"])
            saw_mid_sweep.append(mid["improve"]["status"])
            with pytest.raises(ConflictError):
                improve.request_improve(conn2, ask["id"])
            _, page = _get(http, f"/e/{ask['id']}")
            assert "Improving… (round 1)" in page
        return real_recover(entry)

    monkeypatch.setattr("agent_inbox.improve.recover_context", racing_recover)
    res = improve.request_improve(conn, ask["id"])
    assert res["status"] == "running"
    assert saw_mid_sweep == ["starting"]
    assert len(launched) == 1
    got = store.get_entry(conn, ask["id"])
    assert got["improve"]["status"] == "running"
    assert got["improve"]["inflight"]["pid"] == 90001
    assert "starting" not in got["improve"]

    # Same startup guard applies when restarting a waiting round after a reply.
    store.add_followup(conn, ask["id"], "Missing detail?", via="cli")
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ask["id"]) == "waiting"
    store.add_reply(conn, ask["id"], "Here it is.")
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: True)
    saw_mid_sweep.clear()
    assert improve.advance_entry(conn, ask["id"]) == "restarted"
    assert saw_mid_sweep == ["starting"]
    assert len(launched) == 2
    assert store.get_entry(conn, ask["id"])["improve"]["status"] == "running"


def test_expired_starting_round_fails_so_user_can_retry(conn, monkeypatch):
    from datetime import datetime, timedelta, timezone

    ask = store.create_entry(
        conn, "ask", validate_request({"title": "Stuck starter?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    stale_at = (datetime.now(timezone.utc) - timedelta(seconds=improve.STARTUP_GRACE_SECONDS + 5)).isoformat()
    store.save_improve(conn, ask["id"], {
        "status": "starting",
        "current_round": 1,
        "starting": {"token": "dead", "started_at": stale_at},
        "rounds": [{"round": 1, "feedback": None, "at": stale_at, "status": "starting", "start_seq": 0}],
    })
    improve.sweep(conn)
    got = store.get_entry(conn, ask["id"])
    assert got["improve"]["status"] == "failed"
    assert "failed to start" in got["improve"]["rounds"][0]["error"]


def test_waiting_round_fails_when_followup_delivery_fails_or_unreachable(conn, http, monkeypatch):
    ask1 = store.create_entry(
        conn, "ask", validate_request({"title": "Dead session?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-dead",
    )
    _stub_launch(monkeypatch, alive=True)
    _post(http, f"/e/{ask1['id']}/improve")
    f1 = store.add_followup(conn, ask1["id"], "Need context?", via="cli")
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ask1["id"]) == "waiting"

    # Held does not fail yet (waiting for window reset).
    conn.execute(
        "UPDATE entries SET delivery = %s WHERE id = %s",
        (store._jsonb({"reachability": "held", "delivered_seq": 0}), ask1["id"]),
    )
    assert improve.advance_entry(conn, ask1["id"]) == "waiting"

    # Once dispatch records followup_seq in failed_seqs, the waiting round fails and frees retry.
    conn.execute(
        "UPDATE entries SET delivery = %s WHERE id = %s",
        (
            store._jsonb({
                "delivered_seq": 0,
                "failed_seqs": [f1["seq"]],
                "results": [{"result": "held", "reason": "mode mismatch"}],
            }),
            ask1["id"],
        ),
    )
    assert improve.advance_entry(conn, ask1["id"]) == "failed"
    got1 = store.get_entry(conn, ask1["id"])
    assert got1["improve"]["status"] == "failed"
    assert "mode mismatch" in got1["improve"]["rounds"][0]["error"]
    _, page1 = _get(http, f"/e/{ask1['id']}")
    assert "Improve failed (round 1)" in page1
    assert '<button class="btn improve-main" type="submit">Improve</button>' in page1

    # Unreachable session before follow-up delivery also fails the waiting round.
    ask2 = store.create_entry(
        conn, "ask", validate_request({"title": "Gone session?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-gone",
    )
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: True)
    _post(http, f"/e/{ask2['id']}/improve")
    store.add_followup(conn, ask2["id"], "Still there?", via="cli")
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ask2["id"]) == "waiting"
    conn.execute(
        "UPDATE entries SET delivery = %s WHERE id = %s",
        (store._jsonb({"reachability": "unreachable", "delivered_seq": 0}), ask2["id"]),
    )
    assert improve.advance_entry(conn, ask2["id"]) == "failed"
    got2 = store.get_entry(conn, ask2["id"])
    assert "unreachable" in got2["improve"]["rounds"][0]["error"]

