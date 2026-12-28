"""Opt-in Cursor Stop hook experiment using the existing Inbox poll command."""

from datetime import datetime
import fcntl
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

WINDOW_SECONDS = 2
POLL_EXIT_MARGIN = 0.3
# `agt inbox poll` startup can outlast POLL_EXIT_MARGIN; killing the process at
# `remaining` turned a no-answer window into inbox-unavailable and skipped re-arm.
POLL_PROCESS_SLACK = 1.5
REARM = "Inbox experiment: end this turn with INBOX_WAIT_0077. Do not use tools."


def poll_inbox(dsn, conversation_id, remaining, revision):
	argv = [
		"agt", "inbox", "poll", "--kind", "ask", "--engine", "cursor",
		"--session-id", conversation_id, "--state", "answered",
		"--timeout", str(max(0, remaining - POLL_EXIT_MARGIN)),
	]
	if revision is not None:
		argv.extend(["--rev", revision])
	result = subprocess.run(
		argv, env={**os.environ, "AGENT_INBOX_DSN": dsn}, capture_output=True,
		text=True, check=True, timeout=remaining + POLL_PROCESS_SLACK,
	)
	snapshot = json.loads(result.stdout)
	if not isinstance(snapshot["entries"], list) or not isinstance(snapshot["rev"], str):
		raise ValueError("invalid Inbox snapshot")
	return snapshot


def run(payload, runtime, poll=poll_inbox, clock=time.time, window=WINDOW_SECONDS):
	conversation_id = payload.get("conversation_id")
	if payload.get("status") != "completed" or not isinstance(conversation_id, str):
		return "inactive", {}
	if not re.fullmatch(r"[A-Za-z0-9-]{1,128}", conversation_id):
		return "inactive", {}

	marker_path = runtime / f"{conversation_id}.json"
	try:
		marker = marker_path.open()
	except FileNotFoundError:
		return "inactive", {}

	with marker:
		try:
			fcntl.flock(marker, fcntl.LOCK_EX | fcntl.LOCK_NB)
		except BlockingIOError:
			return "busy", {}
		config = json.load(marker)
		if config.get("active") is not True:
			return "inactive", {}
		entry_id = config["entry_id"]
		# Old random ids (`ib-test`) and current project ids (`at-q1`, `x-q1`).
		if not re.fullmatch(r"(?:ib-[A-Za-z0-9-]{1,128}|(?:x|[a-z]{2,3})-[qi][1-9][0-9]*)", entry_id, flags=re.I):
			return "invalid-marker", {}
		armed_at = float(config["armed_at"])
		deadline = float(config["deadline"])
		now = clock()
		if not math.isfinite(deadline) or not math.isfinite(armed_at) or not armed_at <= now < deadline:
			return "budget-ended", {}
		receipt = runtime / f"{conversation_id}.{entry_id}.consumed"
		if receipt.exists():
			return "duplicate", {}
		window_end = min(now + window, deadline)
		revision = None
		while (remaining := window_end - clock()) > POLL_EXIT_MARGIN:
			try:
				snapshot = poll(config["dsn"], conversation_id, remaining, revision)
			except (OSError, subprocess.SubprocessError, ValueError, KeyError):
				return "inbox-unavailable", {}
			if not marker_path.exists():
				return "inactive", {}
			revision = snapshot["rev"]
			for entry in snapshot["entries"]:
				asker = entry.get("asker") or {}
				if (entry.get("id"), entry.get("kind"), entry.get("state"),
					asker.get("engine"), asker.get("session_id")) != (
					entry_id, "ask", "answered", "cursor", conversation_id
				):
					continue
				answer = entry.get("answer") or {}
				answered_at = answer.get("at", "")
				try:
					answer_time = parse_timestamp(answered_at)
				except (TypeError, ValueError):
					continue
				if not armed_at <= answer_time <= clock() < deadline:
					continue
				message = answer.get("comment") if answer.get("value") == "other" else answer.get("value")
				if isinstance(message, str) and message.strip():
					with receipt.open("x"):
						pass
					return "delivered", {"followup_message": message}
		if window_end == deadline or clock() >= deadline:
			return "budget-ended", {}
		return "rearm", {"followup_message": REARM}


def parse_timestamp(value):
	parsed = datetime.fromisoformat(value)
	if parsed.tzinfo is None:
		raise ValueError("answer timestamp missing time zone")
	return parsed.timestamp()


def main():
	outcome, output = "inactive", {}
	conversation_id = None
	try:
		payload = json.load(sys.stdin)
		conversation_id = payload.get("conversation_id")
		runtime = os.environ.get("INBOX_CURSOR_EXPERIMENT_DIR")
		if runtime:
			outcome, output = run(payload, Path(runtime))
	except (OSError, ValueError, KeyError, TypeError, AttributeError):
		outcome = "invalid-input"
	print(json.dumps({
		"at": time.time(), "conversation_id": conversation_id, "outcome": outcome,
	}), file=sys.stderr)
	print(json.dumps(output))


if __name__ == "__main__":
	main()
