"""Tests for session-review (agt sessions review).

Run: python3 modules/sessions/tests/test_session_review.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
REVIEW = ROOT / "modules" / "sessions" / "session-review"
CURSOR_FIXTURE = pathlib.Path(__file__).resolve().parent / "fixtures" / "cursor-review.jsonl"


def _load_review():
    loader = importlib.machinery.SourceFileLoader("session_review", str(REVIEW))
    spec = importlib.util.spec_from_loader("session_review", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


review = _load_review()


class CursorReviewTest(unittest.TestCase):
    def test_cursor_fixture_tool_calls_reach_the_report(self):
        data = review.parse_transcript(CURSOR_FIXTURE)
        self.assertEqual(data["total_turns"], 2)
        names = [c["name"] for c in data["tool_calls"]]
        self.assertEqual(names, ["Read", "Read", "Shell", "Grep", "Write"])
        self.assertEqual(data["tool_calls"][0]["input"]["file_path"], "/tmp/item.md")

        out = subprocess.check_output([str(REVIEW), str(CURSOR_FIXTURE)], text=True)
        self.assertIn(f"path: {CURSOR_FIXTURE}", out)
        self.assertIn("2 turns, 5 tool calls", out)
        self.assertIn("TOOL USAGE", out)
        self.assertIn("Read", out)
        self.assertIn("Shell", out)
        self.assertIn("READ FILES", out)
        self.assertIn("/tmp/item.md", out)
        self.assertIn("⚠", out)

    def test_claude_shape_still_counts_tool_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "claude.jsonl"
            path.write_text(
                "\n".join(
                    [
                        json.dumps({"type": "user", "message": {"content": "hello"}, "promptId": "p1"}),
                        json.dumps(
                            {
                                "type": "assistant",
                                "message": {
                                    "content": [
                                        {"type": "tool_use", "name": "Read", "input": {"file_path": "a.py"}},
                                        {"type": "tool_use", "name": "Bash", "input": {"command": "pytest -q"}},
                                    ]
                                },
                            }
                        ),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            data = review.parse_transcript(path)
            self.assertEqual(data["total_turns"], 1)
            self.assertEqual([c["name"] for c in data["tool_calls"]], ["Read", "Bash"])


if __name__ == "__main__":
    unittest.main()
