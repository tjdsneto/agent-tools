from datetime import datetime, timezone
import json
from pathlib import Path
import runpy
import subprocess

import pytest
from limits import PATIENCE

stop = runpy.run_path(str(
	Path(__file__).parents[1] / "experiments" / "cursor-stop" / "stop.py"
))


@pytest.fixture
def listener(tmp_path):
	marker = tmp_path / "session-b.json"
	marker.write_text(json.dumps({
		"active": True, "entry_id": "ib-test", "armed_at": 100, "deadline": 105,
		"dsn": "disposable fixture",
	}))
	return marker


def row(session="session-b", at=100):
	return {
		"id": "ib-test", "kind": "ask", "state": "answered",
		"asker": {"engine": "cursor", "session_id": session},
		"answer": {
			"at": datetime.fromtimestamp(at, timezone.utc).isoformat(),
			"value": "other", "comment": "INBOX_ANSWER_0077",
		},
	}


def invoke(marker, poll, clock, session="session-b"):
	return stop["run"](
		{"status": "completed", "conversation_id": session},
		marker.parent, poll=poll, clock=clock,
	)


def test_exact_session_and_duplicate(listener):
	calls = []

	def poll(dsn, session_id, remaining, revision):
		calls.append((dsn, session_id, revision))
		assert 0 < remaining <= 2
		return {"rev": "snapshot", "entries": [row("session-a"), row()]}

	assert invoke(listener, poll, lambda: 101) == (
		"delivered", {"followup_message": "INBOX_ANSWER_0077"},
	)
	assert invoke(listener, poll, lambda: 101) == ("duplicate", {})
	assert calls == [("disposable fixture", "session-b", None)]


@pytest.mark.parametrize("entries", [[row("session-a")], [row(at=99)], []])
def test_stale_wrong_session_or_empty_rearms_then_budget_ends(listener, entries):
	timestamps = iter([100, 100, 101, 102, 102])
	revisions = []

	def poll(_dsn, _session_id, _remaining, revision):
		revisions.append(revision)
		return {"rev": "snapshot", "entries": entries}

	assert invoke(listener, poll, lambda: next(timestamps)) == (
		"rearm", {"followup_message": stop["REARM"]},
	)
	assert revisions == [None, "snapshot"]
	assert invoke(listener, poll, lambda: 105) == ("budget-ended", {})
	assert revisions == [None, "snapshot"]


def test_poll_returning_at_total_deadline_does_not_rearm(listener):
	now = 100

	def poll(*_):
		nonlocal now
		now = 105
		return {"rev": "snapshot", "entries": []}

	assert invoke(listener, poll, lambda: now) == ("budget-ended", {})


def test_current_project_entry_id_is_accepted(tmp_path):
	marker = tmp_path / "session-b.json"
	marker.write_text(json.dumps({
		"active": True, "entry_id": "at-q1", "armed_at": 100, "deadline": 105,
		"dsn": "disposable fixture",
	}))

	def poll(_dsn, session_id, _remaining, _revision):
		assert session_id == "session-b"
		entry = row()
		entry["id"] = "at-q1"
		return {"rev": "snapshot", "entries": [entry]}

	assert invoke(marker, poll, lambda: 101) == (
		"delivered", {"followup_message": "INBOX_ANSWER_0077"},
	)


def test_missing_and_disabled_listener(listener):
	def poll(*_):
		pytest.fail("inactive listeners must not poll")

	assert invoke(listener, poll, lambda: 101, session="session-a") == ("inactive", {})
	listener.write_text('{"active": false}')
	assert invoke(listener, poll, lambda: 101) == ("inactive", {})


@pytest.mark.parametrize("error", [
	FileNotFoundError(), subprocess.TimeoutExpired("agt", 1),
	subprocess.CalledProcessError(1, "agt"),
])
def test_unavailable_inbox(listener, error):
	def poll(*_):
		raise error

	assert invoke(listener, poll, lambda: 101) == ("inbox-unavailable", {})


def test_hook_process_can_read_the_disposable_inbox(conn, inbox_db, tmp_path, monkeypatch):
	import os
	import shlex
	import sys
	import time

	from agent_inbox.store import answer, create_entry
	from agent_inbox.validate import validate_request

	agt = tmp_path / "agt"
	# Route only the agt inbox command to this checkout's unmodified Inbox CLI.
	agt.write_text(
		'#!/bin/sh\n[ "$1" = inbox ] || exit 2\nshift\n'
		f'exec {shlex.quote(sys.executable)} -m agent_inbox.cli "$@"\n'
	)
	agt.chmod(0o700)
	monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
	monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "src"))
	monkeypatch.setenv("INBOX_CURSOR_EXPERIMENT_DIR", str(tmp_path))
	request = validate_request({
		"title": "Disposable hook answer",
		"control": {"type": "choice", "options": [
			{"id": "INBOX_ANSWER_0077", "label": "Send marker"},
			{"id": "skip", "label": "Skip"},
		]},
	}, "ask")
	entry = create_entry(conn, "ask", request, engine="cursor", session_id="session-real-store")
	now = time.time()
	(tmp_path / "session-real-store.json").write_text(json.dumps({
		"active": True, "entry_id": entry["id"], "armed_at": now,
		"deadline": now + 30, "dsn": inbox_db,
	}))
	answer(conn, entry["id"], "INBOX_ANSWER_0077")

	def hook():
		return subprocess.run(
			[sys.executable, stop["__file__"]],
			input=json.dumps({"conversation_id": "session-real-store", "status": "completed"}),
			capture_output=True, text=True, timeout=PATIENCE, check=True,
		)

	first = hook()
	assert json.loads(first.stdout) == {"followup_message": "INBOX_ANSWER_0077"}
	assert json.loads(first.stderr)["outcome"] == "delivered"
	second = hook()
	assert json.loads(second.stdout) == {}
	assert json.loads(second.stderr)["outcome"] == "duplicate"


def test_live_poll_no_answer_rearms(conn, inbox_db, tmp_path, monkeypatch):
	import os
	import shlex
	import sys
	import time

	from agent_inbox.store import create_entry
	from agent_inbox.validate import validate_request

	agt = tmp_path / "agt"
	agt.write_text(
		'#!/bin/sh\n[ "$1" = inbox ] || exit 2\nshift\n'
		f'exec {shlex.quote(sys.executable)} -m agent_inbox.cli "$@"\n'
	)
	agt.chmod(0o700)
	monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
	monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "src"))
	monkeypatch.setenv("INBOX_CURSOR_EXPERIMENT_DIR", str(tmp_path))
	request = validate_request({
		"title": "Disposable hook wait",
		"control": {"type": "text", "size": "short"},
	}, "ask")
	entry = create_entry(conn, "ask", request, engine="cursor", session_id="session-no-answer")
	now = time.time()
	(tmp_path / "session-no-answer.json").write_text(json.dumps({
		"active": True, "entry_id": entry["id"], "armed_at": now,
		"deadline": now + 30, "dsn": inbox_db,
	}))

	result = subprocess.run(
		[sys.executable, stop["__file__"]],
		input=json.dumps({"conversation_id": "session-no-answer", "status": "completed"}),
		capture_output=True, text=True, timeout=PATIENCE, check=True,
	)
	assert json.loads(result.stderr)["outcome"] == "rearm", result.stderr
	assert json.loads(result.stdout) == {"followup_message": stop["REARM"]}
