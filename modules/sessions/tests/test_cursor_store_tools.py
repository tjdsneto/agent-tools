"""Session tools that open or refuse Cursor transcript stores."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
REVIEW = ROOT / "modules" / "sessions" / "session-review"
LOCATE = ROOT / "modules" / "sessions" / "session-locate"
LIST = ROOT / "modules" / "sessions" / "list-sessions"
ACTIVE = ROOT / "modules" / "sessions" / "active-sessions"
REPORT = ROOT / "modules" / "sessions" / "session-report"
CONTEXT = ROOT / "modules" / "sessions" / "session-context"
AGENTS_ID = "0b8d0ee4-0712-4031-b302-9baee52bc02c"


def _load_review():
    loader = importlib.machinery.SourceFileLoader("session_review_stores", str(REVIEW))
    spec = importlib.util.spec_from_loader("session_review_stores", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


review = _load_review()


def _write_jsonl(path: pathlib.Path, marker: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"role": "user", "message": {"content": marker}}) + "\n", encoding="utf-8")


class CursorStoreToolsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self._tmp.name)
        self.classic = self.base / "classic"
        self.agents = self.base / "agents"
        self.registry = self.base / "registry.json"
        self.classic.mkdir()
        self.agents.mkdir()
        self.agents_jsonl = (
            self.agents / "Users-tjdsneto-cursor-0080-ws" / "agent-transcripts" / AGENTS_ID / f"{AGENTS_ID}.jsonl"
        )
        self.wrong_jsonl = (
            self.classic / "Users-tjdsneto-cursor-0080-ws" / "agent-transcripts" / AGENTS_ID / f"{AGENTS_ID}.jsonl"
        )
        _write_jsonl(self.agents_jsonl, "GLASS-0080 seed")
        _write_jsonl(self.wrong_jsonl, "resume-only")
        self.registry.write_text(
            json.dumps({
                "version": 1,
                "sessions": [{
                    "session_id": AGENTS_ID,
                    "agent_type": "cursor",
                    "cursor_chat_kind": "agents",
                    "directory": "/Users/tjdsneto/cursor-0080-ws",
                }],
            }),
            encoding="utf-8",
        )
        self.env = os.environ.copy()
        self.env["AGENT_REGISTRY_PATH"] = str(self.registry)
        self.env["CURSOR_PROJECTS_DIR"] = str(self.classic)
        self.env["CURSOR_AGENTS_PROJECTS_DIR"] = str(self.agents)
        self._old = {
            key: os.environ.get(key)
            for key in ("AGENT_REGISTRY_PATH", "CURSOR_PROJECTS_DIR", "CURSOR_AGENTS_PROJECTS_DIR")
        }
        os.environ.update({
            "AGENT_REGISTRY_PATH": str(self.registry),
            "CURSOR_PROJECTS_DIR": str(self.classic),
            "CURSOR_AGENTS_PROJECTS_DIR": str(self.agents),
        })

    def tearDown(self):
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def test_review_by_id_opens_the_agents_store(self):
        proc = subprocess.run(
            [str(REVIEW), AGENTS_ID],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(str(self.agents_jsonl), proc.stdout)
        self.assertNotIn(str(self.wrong_jsonl), proc.stdout)

    def test_review_refuses_the_later_classic_style_file(self):
        proc = subprocess.run(
            [str(REVIEW), str(self.wrong_jsonl)],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn(str(self.agents_jsonl), proc.stderr)

    def test_locate_says_it_cannot_see_cursor_stores(self):
        proc = subprocess.run(
            [str(LOCATE), str(self.base)],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertIn("cannot see Cursor stores", proc.stderr)
        self.assertIn("~/.grok/agent-host-daemon/projects", proc.stderr)

    def test_list_active_report_say_they_cannot_see_cursor_stores(self):
        for cmd in ([str(LIST), "--all", "--limit", "1"], [str(ACTIVE)], [str(REPORT)]):
            proc = subprocess.run(cmd, capture_output=True, text=True, env=self.env, check=False)
            self.assertIn("cannot see Cursor stores", proc.stderr, cmd)

    def test_context_without_a_path_says_it_cannot_see_cursor_stores(self):
        proc = subprocess.run(
            [str(CONTEXT)],
            input=json.dumps({"session_id": AGENTS_ID}),
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("cannot see Cursor stores", proc.stdout)


if __name__ == "__main__":
    unittest.main()
