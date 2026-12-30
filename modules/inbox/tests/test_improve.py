from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from agent_inbox import artifacts, clarity, cli, improve, serve, store, web
from agent_inbox.errors import ConflictError, ValidationError
from agent_inbox.validate import validate_request
from limits import PATIENCE

CHOICE = {
    "type": "choice",
    "options": [
        {"id": "approve", "label": "Approve", "recommended": True},
        {"id": "hold", "label": "Hold"},
    ],
}
# A script question names what it is about.
SOURCE = {"kind": "ana-issue", "project": "my-proj", "id": "0110", "title": "Worker lease"}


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
    with urllib.request.urlopen(f"{base}{path}", timeout=PATIENCE) as resp:
        return resp.status, resp.read().decode("utf-8")


def _post(base: str, path: str, body: str = "") -> tuple[int, str | None, str]:
    req = urllib.request.Request(f"{base}{path}", data=body.encode(), method="POST")
    try:
        with _OPENER.open(req, timeout=PATIENCE) as resp:
            return resp.status, resp.headers.get("Location"), resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Location"), exc.read().decode("utf-8")


def _stub_launch(monkeypatch, *, alive: bool = True):
    launched: list[dict] = []

    def fake_start(entry_id: str, round_num: int, brief: str) -> dict:
        launched.append({"entry_id": entry_id, "round": round_num, "brief": brief})
        return {"round": round_num, "pid": 90000 + len(launched)}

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


def _assert_improve_on_chip_line_and_dismiss_in_menu(html: str) -> None:
    """Improve ends the entry's chip line; Dismiss stays in the bar's "…" menu (0086)."""
    chip_at = html.index('<div class="meta sub">')
    split_at = html.index('<div class="sub-actions"><div class="improve-split">')
    title_end = html.index("</h1>")
    assert title_end < chip_at < split_at
    assert html.count('class="improve-split"') == 1
    menu_at = html.index('<details class="more-menu">')
    assert "data-dismiss" in html[menu_at:html.index("</details>", menu_at)]
    assert "data-dismiss" not in html[chip_at:split_at]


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
    _assert_improve_on_chip_line_and_dismiss_in_menu(ask_html)

    _, post_html = _get(http, f"/e/{post['id']}")
    assert 'class="improve-split"' in post_html and "Improve with feedback…" in post_html
    _assert_improve_on_chip_line_and_dismiss_in_menu(post_html)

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
    ask = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Approve split?",
            "summary": "Need lease.",
            "context": "The previous worker crashed after step 1.",
            "detail": "Old detail.",
            "control": CHOICE,
        }, "ask"),
        engine="cursor", session_id="sess-abc-123",
    )
    store.add_followup(conn, ask["id"], "Why is the current lease broken?", via="web")
    store.add_reply(conn, ask["id"], "Because step 1 clears it.")
    # Simulate a prior control revision so revisions appear in the brief.
    store.revise(conn, ask["id"], CHOICE)

    launched = _stub_launch(monkeypatch, alive=True)
    monkeypatch.setattr(improve.reach, "resolve", lambda sid: {
        "agent_type": "cursor", "title": "Split the queue worker", "summary": "Step 1 clears the lease.",
        "transcript_path": "/private/raw.jsonl",
    })
    monkeypatch.setattr(improve.topics, "path_for", lambda **kwargs: [{"title": "Queue safety"}])
    skill = tmp_path / "SKILL.md"
    skill.write_text(
        improve._CRAFT_SKILL.read_text().replace(
            "Never leave it unchanged", "Name the affected queue first. Never leave it unchanged",
        ) + "\n## Unrelated instructions\nUnrelated guidance sentinel.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(improve, "_CRAFT_SKILL", skill)
    _post(http, f"/e/{ask['id']}/improve", "feedback=add+a+diagram")
    brief = launched[0]["brief"]
    assert "Name the affected queue first." in brief
    assert "Unrelated guidance sentinel." not in brief
    assert "## Deliverable" not in brief
    assert '{"update":' in brief
    assert "Follow-up is available this attempt." in brief
    assert "The inbox validates and applies the update" in brief
    assert "Approve split?" in brief
    assert "### Current context" in brief
    assert "The previous worker crashed after step 1." in brief
    assert "Only title, summary, digest, links, context, detail, and html are accepted." in brief
    assert "Why is the current lease broken?" in brief
    assert "Because step 1 clears it." in brief
    assert "Round: 1" in brief or "Improve round: 1" in brief
    assert "add a diagram" in brief
    assert "Split the queue worker" in brief
    assert "Step 1 clears the lease." in brief
    assert "/private/raw.jsonl" not in brief
    assert "topic context: Queue safety" in brief
    assert "NEVER modify options or control" in brief

    monkeypatch.setenv("AGENT_INBOX_CLAUDE", "/usr/bin/true")
    argv = improve.crafter_argv()
    assert "-p" in argv and brief not in argv
    assert argv[argv.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in argv
    assert "--no-session-persistence" in argv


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
        validate_request({"title": "Approve lease?", "control": CHOICE, "source": SOURCE}, "ask"),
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
    assert "Follow-up is available this attempt." not in brief
    assert "Follow-up is unavailable this attempt." in brief


def test_followup_waits_for_reply_then_restarts_and_finishes_round(conn, http, monkeypatch):
    ask = store.create_entry(
        conn, "ask",
        validate_request({"title": "Vague question?", "summary": "Short.", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    launched = _stub_launch(monkeypatch, alive=True)

    _post(http, f"/e/{ask['id']}/improve")
    assert len(launched) == 1

    monkeypatch.setattr(improve, "_read_result", lambda _: {"followup": "What happened before this crash?"})
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ask["id"]) == "waiting"

    waiting = store.get_entry(conn, ask["id"])
    assert waiting["improve"]["status"] == "waiting"
    assert waiting["improve"]["rounds"][0]["status"] == "waiting"
    followup = waiting["thread"][-1]
    assert waiting["improve"]["rounds"][0]["followup_seq"] == followup["seq"]
    assert f'--reply-token {followup["reply_token"]}' in followup["text"]
    _, page = _get(http, f"/e/{ask['id']}")
    assert "Improving… (round 1)" in page

    # Still waiting if no reply has arrived.
    assert improve.advance_entry(conn, ask["id"]) == "waiting"
    assert len(launched) == 1

    # Original session replies; sweep restarts the same round with the reply in the brief.
    store.add_reply(conn, ask["id"], "Unrelated reply.")
    with pytest.raises(ValidationError):
        store.add_reply(conn, ask["id"], "Wrong token.", reply_token="from-another-entry")
    assert improve.advance_entry(conn, ask["id"]) == "waiting"
    r = store.add_reply(conn, ask["id"], "Worker 2 crashed after step 1.", reply_token=followup["reply_token"])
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

    monkeypatch.setattr(improve, "_read_result", lambda _: {"update": {
        "title": "Clearer question?",
        "summary": "Plain summary.",
        "context": "Worker 2 crashed after step 1.",
        "detail": "Restart from the saved lease.",
    }})
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ask["id"]) == "done"

    done = store.get_entry(conn, ask["id"])
    assert done["improve"]["status"] == "done"
    assert done["improve"]["rounds"][0]["status"] == "done"
    assert done["context"] == "Worker 2 crashed after step 1."
    _, page_done = _get(http, f"/e/{ask['id']}")
    assert "Improving… (round 1)" not in page_done
    assert "Clearer question?" in page_done
    assert '<details class="entry-fold"><summary>Remember the context</summary>' in page_done
    assert "Worker 2 crashed after step 1." in page_done

    # Clicking Improve again starts round 2 with round-2 simplification guidance.
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: True)
    _post(http, f"/e/{ask['id']}/improve")
    assert len(launched) == 3
    assert launched[2]["round"] == 2
    assert "Improve round: 2" in launched[2]["brief"]
    assert "Go further toward simplification" in launched[2]["brief"]


@pytest.mark.parametrize("session_id", [None, "s-ana"])
def test_ana_ask_is_unreachable_and_script_ask_no_followup(conn, http, monkeypatch, session_id):
    # Tiago, 2026-12-14: an ana agent's question gets no Improve follow-up (0148 adds it);
    # the rewrite states the facts it is missing. That holds even when the ask carries a session id.
    ana_ask = store.create_entry(
        conn, "ask", validate_request({"title": "Ana ask?", "control": CHOICE, "source": SOURCE}, "ask"),
        script="autopilot", session_id=session_id,
        asker_identity={"attended": False, "agent": "worker", "item": "0110"},
    )
    script_ask = store.create_entry(
        conn, "ask", validate_request({"title": "Cron ask?", "control": CHOICE, "source": SOURCE}, "ask"),
        script="nightly-cron",
    )
    launched = _stub_launch(monkeypatch, alive=True)

    _post(http, f"/e/{script_ask['id']}/improve")
    assert "Follow-up is unavailable this attempt." in launched[0]["brief"]
    assert "Improve cannot ask" not in launched[0]["brief"]
    # The brief carries the clarity checker's own title and summary limits.
    assert f"title to {clarity.LIMITS['title_characters']} characters or fewer" in launched[0]["brief"]
    assert f"summary to {clarity.LIMITS['summary_words']} words or fewer" in launched[0]["brief"]

    _post(http, f"/e/{ana_ask['id']}/improve")
    brief = launched[1]["brief"]
    assert "Follow-up is unavailable this attempt." in brief
    assert "Follow-up is available this attempt." not in brief
    assert "The author is an ana agent, which Improve cannot ask." in brief
    assert "Name each fact the rewrite is missing on the page" in brief

    # A crafter that asks anyway queues nothing for the agent, and Improve stays retryable.
    monkeypatch.setattr(improve, "_read_result", lambda _: {"followup": "Missing item context?"})
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ana_ask["id"]) == "failed"
    saved = store.get_entry(conn, ana_ask["id"])
    assert not saved["thread"]
    assert "unavailable author" in saved["improve"]["rounds"][-1]["error"]

    # The retry rewrites from what it has and states the missing facts on the page.
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: True)
    assert improve.request_improve(conn, ana_ask["id"])["round"] == 2
    rewrite = {
        "title": "Approve the lease change for item 0110?",
        "detail": "## Context\n\nStill unknown: which run hit the crash, and when it ran.",
    }
    monkeypatch.setattr(improve, "_read_result", lambda _: {"update": rewrite})
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ana_ask["id"]) == "done"
    saved = store.get_entry(conn, ana_ask["id"])
    assert saved["title"] == rewrite["title"]
    assert "Still unknown" in saved["detail"]
    assert saved["control"] == ana_ask["control"]
    assert not saved["thread"]
    assert len(launched) == 3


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


@pytest.mark.parametrize("install", ["override", "path", "nvm"])
def test_start_crafter_applies_subprocess_response_to_selected_entry(conn, monkeypatch, tmp_path, install):
    import shlex
    import time

    ask = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Approve a separate lease for production picks?",
            "summary": "Workers need a lease.",
            "detail": "Step lease clears too early.",
            "control": CHOICE,
            "source": SOURCE,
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
    store.update_entry(conn, eid, {"html": "x" * 2_000_000})
    store.update_entry(conn, eid, {"html": "<p>Current page</p>"})
    envelope = json.dumps({"result": json.dumps({"update": json.loads(updated_payload)})})
    home = tmp_path / "home"
    bin_dir = tmp_path / "bin"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("NVM_DIR", raising=False)
    monkeypatch.delenv("AGENT_INBOX_CLAUDE", raising=False)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    if install == "nvm":
        versions = home / ".nvm" / "versions" / "node"
        older = versions / "v9.10.0" / "bin"
        older.mkdir(parents=True)
        (older / "claude").write_text("#!/bin/sh\nexit 1\n")
        (older / "claude").chmod(0o755)
        bin_dir = versions / "v24.1.0" / "bin"
    bin_dir.mkdir(parents=True)
    fake_claude = bin_dir / "claude"
    fake_claude.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        'test -z "${AGENT_INBOX_DSN:-}"\n'
        "grep -q '## Current entry'\n"
        f"printf '%s\\n' {shlex.quote(envelope)}\n"
    )
    fake_claude.chmod(0o755)
    if install == "nvm":
        # npm launchers can depend on a Node runtime outside the service's PATH.
        node = bin_dir / "node"
        fake_claude.rename(node)
        fake_claude.write_text("#!/usr/bin/env node\n")
        fake_claude.chmod(0o755)
    if install == "override":
        overridden = bin_dir / "configured-claude"
        fake_claude.rename(overridden)
        fake_claude.write_text("#!/bin/sh\nexit 1\n")
        fake_claude.chmod(0o755)
        monkeypatch.setenv("AGENT_INBOX_CLAUDE", str(overridden))
    monkeypatch.setenv("AGENT_INBOX_DSN", conn.info.dsn)
    monkeypatch.setenv("TMPDIR", str(tmp_path))

    res = improve.request_improve(conn, eid)
    assert res["status"] == "running"
    deadline = time.monotonic() + PATIENCE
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
    assert list(tmp_path.glob("inbox-improve-*")) == []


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
    monkeypatch.setattr(improve, "_read_result", lambda _: {"followup": "Missing detail?"})
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ask["id"]) == "waiting"
    followup = store.get_entry(conn, ask["id"])["thread"][-1]
    store.add_reply(conn, ask["id"], "Here it is.", reply_token=followup["reply_token"])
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
    monkeypatch.setattr(improve, "_read_result", lambda _: {"followup": "Need context?"})
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ask1["id"]) == "waiting"

    f1 = store.get_entry(conn, ask1["id"])["thread"][-1]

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

    # A delivered follow-up can still become stranded.
    ask2 = store.create_entry(
        conn, "ask", validate_request({"title": "Gone session?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-gone",
    )
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: True)
    _post(http, f"/e/{ask2['id']}/improve")
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, ask2["id"]) == "waiting"
    f2 = store.get_entry(conn, ask2["id"])["thread"][-1]
    conn.execute(
        "UPDATE entries SET delivery = %s WHERE id = %s",
        (store._jsonb({"reachability": "unreachable", "delivered_seq": f2["seq"]}), ask2["id"]),
    )
    assert improve.advance_entry(conn, ask2["id"]) == "failed"
    got2 = store.get_entry(conn, ask2["id"])
    assert "unreachable" in got2["improve"]["rounds"][0]["error"]


def test_unrelated_actions_cannot_complete_or_redirect_crafter(conn, monkeypatch, tmp_path):
    ask = store.create_entry(
        conn, "ask", validate_request({"title": "Vague?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    eid = ask["id"]
    _stub_launch(monkeypatch, alive=False)
    improve.request_improve(conn, eid)
    note = tmp_path / "note.txt"
    note.write_text("manual evidence")
    store.update_entry(conn, eid, {}, files=[artifacts.read_file(str(note))])
    store.add_followup(conn, eid, "Manual follow-up")
    assert improve.advance_entry(conn, eid) == "failed"
    assert len(store.get_entry(conn, eid)["thread"]) == 1


def test_pending_followup_times_out(conn, monkeypatch):
    entry = store.create_entry(
        conn, "ask", validate_request({"title": "Vague?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    eid = entry["id"]
    _stub_launch(monkeypatch, alive=False)
    monkeypatch.setattr(improve, "_read_result", lambda _: {"followup": "Can you clarify?"})
    improve.request_improve(conn, eid)
    assert improve.advance_entry(conn, eid) == "waiting"
    monkeypatch.setattr(improve, "REPLY_TIMEOUT_SECONDS", 0)
    assert improve.advance_entry(conn, eid) == "failed"
    assert "did not reply" in store.get_entry(conn, eid)["improve"]["rounds"][-1]["error"]


def test_running_attempt_times_out_and_ignores_late_result(conn, monkeypatch, tmp_path):
    from datetime import datetime, timedelta, timezone
    from unittest.mock import Mock

    entry = store.create_entry(
        conn, "ask", validate_request({"title": "Original?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    eid = entry["id"]
    outputs = [tmp_path / "first", tmp_path / "retry"]
    launched = _stub_launch(monkeypatch)
    stub_start = improve.start_crafter

    def start(entry_id, round_num, brief):
        attempt = stub_start(entry_id, round_num, brief)
        return {**attempt, "out": str(outputs[round_num - 1])}

    monkeypatch.setattr(improve, "start_crafter", start)
    improve.request_improve(conn, eid)
    saved = store.get_entry(conn, eid)["improve"]
    overdue = datetime.now(timezone.utc) - timedelta(seconds=improve.CRAFTER_TIMEOUT_SECONDS + 1)
    saved["inflight"]["started_at"] = overdue.isoformat()
    store.save_improve(conn, eid, saved)
    child = Mock()
    monkeypatch.setitem(improve._children, saved["inflight"]["pid"], (child, str(outputs[0])))

    improve.sweep(conn)
    child.kill.assert_called_once_with()
    failed = store.get_entry(conn, eid)["improve"]
    assert failed["status"] == "failed"
    assert "timed out" in failed["rounds"][-1]["error"]
    assert "inflight" not in failed
    assert improve.request_improve(conn, eid)["round"] == 2
    assert len(launched) == 2

    outputs[0].write_text(json.dumps({"result": json.dumps({"update": {"title": "Late?"}})}))
    assert improve.advance_entry(conn, eid) == "running"
    outputs[1].write_text(json.dumps({"result": json.dumps({"update": {"title": "Current?"}})}))
    monkeypatch.setattr(improve, "pid_alive", lambda pid: False)
    assert improve.advance_entry(conn, eid) == "done"
    assert store.get_entry(conn, eid)["title"] == "Current?"


def test_choice_change_makes_inflight_followup_stale(conn, monkeypatch):
    entry = store.create_entry(
        conn, "ask", validate_request({"title": "Vague?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    eid = entry["id"]
    _stub_launch(monkeypatch, alive=False)
    improve.request_improve(conn, eid)
    edited = {"type": "choice", "options": [{"id": "take", "label": "Take"}, {"id": "wait", "label": "Wait"}]}
    store.revise(conn, eid, edited)
    monkeypatch.setattr(improve, "_read_result", lambda _: {"followup": "Can you clarify?"})

    assert improve.advance_entry(conn, eid) == "failed"
    saved = store.get_entry(conn, eid)
    assert not saved["thread"]
    assert "entry changed" in saved["improve"]["rounds"][-1]["error"]
    assert improve.request_improve(conn, eid)["round"] == 2


@pytest.mark.parametrize("edit_choices", [False, True])
def test_waiting_round_preserves_edits_after_matching_reply(conn, monkeypatch, edit_choices):
    entry = store.create_entry(
        conn, "ask", validate_request({"title": "Vague?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    eid = entry["id"]
    launched = _stub_launch(monkeypatch, alive=False)
    improve.request_improve(conn, eid)
    monkeypatch.setattr(improve, "_read_result", lambda _: {"followup": "Can you clarify?"})
    assert improve.advance_entry(conn, eid) == "waiting"
    followup = store.get_entry(conn, eid)["thread"][-1]

    if edit_choices:
        store.revise(conn, eid, {
            "type": "choice", "options": [{"id": "take", "label": "Take"}, {"id": "wait", "label": "Wait"}],
        })
    else:
        store.update_entry(conn, eid, {"title": "Keep this title?"})
    edited = store.get_entry(conn, eid)
    store.add_reply(conn, eid, "Here are the facts.", reply_token=followup["reply_token"])

    assert improve.advance_entry(conn, eid) == "failed"
    assert len(launched) == 1
    saved = store.get_entry(conn, eid)
    assert saved["title"] == edited["title"]
    assert saved["control"] == edited["control"]
    assert "entry changed" in saved["improve"]["rounds"][-1]["error"]
    assert improve.request_improve(conn, eid)["round"] == 2
    assert len(launched) == 2


@pytest.mark.parametrize("reach_at_launch, reach_at_result", [
    ("unreachable", "unreachable"),
    ("unreachable", "live"),
    ("live", "unreachable"),
])
def test_unreachable_author_cannot_get_crafter_followup(conn, monkeypatch, reach_at_launch, reach_at_result):
    entry = store.create_entry(
        conn, "ask", validate_request({"title": "Vague?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    eid = entry["id"]
    launched = _stub_launch(monkeypatch, alive=False)

    def set_reachability(value):
        conn.execute(
            "UPDATE entries SET delivery = %s WHERE id = %s",
            (store._jsonb({"reachability": value}), eid),
        )

    set_reachability(reach_at_launch)
    improve.request_improve(conn, eid)
    brief = launched[0]["brief"]
    assert ("Follow-up is available this attempt." in brief) == (reach_at_launch == "live")
    if reach_at_launch == "unreachable":
        assert "state any unfillable gap plainly" in brief
    assert "agt inbox followup" not in brief
    assert "agt inbox update" not in brief
    set_reachability(reach_at_result)
    monkeypatch.setattr(improve, "_read_result", lambda _: {"followup": "Can you clarify?"})

    assert improve.advance_entry(conn, eid) == "failed"
    saved = store.get_entry(conn, eid)
    assert not saved["thread"]
    assert "unavailable author" in saved["improve"]["rounds"][-1]["error"]

    set_reachability("unreachable")
    improve.request_improve(conn, eid)
    rewrite = {"title": "Clearer title", "detail": "The dates still need confirmation."}
    monkeypatch.setattr(improve, "_read_result", lambda _: {"update": rewrite})
    assert improve.advance_entry(conn, eid) == "done"
    saved = store.get_entry(conn, eid)
    assert saved["detail"] == rewrite["detail"]
    assert saved["control"] == entry["control"]
    assert not saved["thread"]
