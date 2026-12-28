from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from agent_inbox.clarity import measure


CHECKER = Path(__file__).resolve().parents[3] / "skills/agent/agent-inbox/scripts/check-ask-clarity"
CONTEXT = (
    "The team is deciding how to finish the work. The current version is ready to try, and "
    "the decision affects whether the team can proceed this week or needs another round."
)


def check_title(title: str, **metadata):
    return subprocess.run(
        [sys.executable, str(CHECKER), "--attached"],
        input=json.dumps({"title": title, "context": CONTEXT, **metadata}),
        text=True,
        capture_output=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("before", "after", "flags"),
    [
        (
            "Cursor CLI resume experiment needs a zero-spend login",
            "Can you set up a free Cursor CLI login so the resume experiment can run?",
            {"title_missing_question_mark"},
        ),
        (
            'agent-tools: refined skills/ layout after "B is closer"?',
            "Fold the eight loose skills into folders, or keep them at the top of skills/?",
            {"title_project_prefix", "title_earlier_answer"},
        ),
        (
            "Ship 0067 blocked: master fails test_autopilot.py while Claude budget is unavailable — how to unblock?",
            "Claude quota is out and ana's tests fail: fix the test, wait, or ship anyway?",
            {"title_characters", "title_leading_id"},
        ),
        (
            "Close issue 0092 (manifest entry for agt models) as already done on main?",
            '"agt models" is already in the manifest on main. Close the issue?',
            {"title_leading_id"},
        ),
        (
            "Shipping blocked: uncommitted autopilot/config.json change (maxAgents 2→3)",
            "Keep the uncommitted maxAgents 2→3 change in ana's autopilot config?",
            {"title_missing_question_mark"},
        ),
        (
            "0259 (the MCP watch URLs) is reverted off master and the shipper can't re-apply it — how should it go live?",
            'Should I merge "MCP returns watch URLs" once myself, or wait for the shipper?',
            {"title_characters", "title_leading_id"},
        ),
    ],
)
def test_proposal_title_rewrites(before, after, flags):
    old = check_title(before)
    assert old.returncode == 1, old.stderr
    assert {line.split(":")[0][5:] for line in old.stdout.splitlines() if line.startswith("OVER ")} == flags

    new = check_title(after)
    assert new.returncode == 0, new.stdout + new.stderr


@pytest.mark.parametrize(
    "title",
    [
        "Espelhos e tomadas: Pial pela Construfic (~R$ 8,6k) ou pela Jabu (~R$ 10k)?",
        "Should we ship after the test passes?",
        "Can we close the manifest change (0092)?",
        "É" * 79 + "?",
    ],
)
def test_valid_title_formats(title):
    result = check_title(title)
    assert result.returncode == 0, result.stdout + result.stderr


def test_plain_project_name_is_a_prefix_when_supplied():
    result = check_title("ana: Should the worker retry?", project="ana")
    assert result.returncode == 1, result.stderr
    assert "OVER title_project_prefix: 1" in result.stdout


def test_report_titles_can_be_statements():
    result = measure({"title": "Inbox tests passed", "context": CONTEXT})
    assert not any(name.startswith("title_") for name in result)
