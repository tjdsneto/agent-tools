"""Tests for session-search (agt sessions search).

Run: python3 -m unittest modules/sessions/tests/test_session_search.py -v
  or: python3 modules/sessions/tests/test_session_search.py

All tests operate exclusively on synthetic temporary fixture transcripts.
"""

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
SESSION_SEARCH_PATH = ROOT / "modules" / "sessions" / "session-search"


def _load_session_search():
    loader = importlib.machinery.SourceFileLoader("session_search", str(SESSION_SEARCH_PATH))
    spec = importlib.util.spec_from_loader("session_search", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


ss = _load_session_search()


def _write_jsonl(path: pathlib.Path, records: list[dict | str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [r if isinstance(r, str) else json.dumps(r) for r in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class TestSessionSearch(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self._tmp.name)
        self.claude_dir = self.base / "claude"
        self.cursor_dir = self.base / "cursor"
        self.codex_dir = self.base / "codex"
        self.claude_dir.mkdir()
        self.cursor_dir.mkdir()
        self.codex_dir.mkdir()
        self.agents_dir = self.base / "agents"
        self.agents_dir.mkdir()
        self.registry = self.base / "registry.json"
        self.registry.write_text(json.dumps({"version": 1, "sessions": []}), encoding="utf-8")
        self._old_registry = os.environ.get("AGENT_REGISTRY_PATH")
        os.environ["AGENT_REGISTRY_PATH"] = str(self.registry)
        os.environ["CURSOR_PROJECTS_DIR"] = str(self.cursor_dir)
        os.environ["CURSOR_AGENTS_PROJECTS_DIR"] = str(self.agents_dir)
        self.dirs = {
            "claude": self.claude_dir,
            "cursor": self.cursor_dir,
            "cursor_agents": self.agents_dir,
            "codex": self.codex_dir,
        }

    def tearDown(self):
        if self._old_registry is None:
            os.environ.pop("AGENT_REGISTRY_PATH", None)
        else:
            os.environ["AGENT_REGISTRY_PATH"] = self._old_registry
        os.environ.pop("CURSOR_PROJECTS_DIR", None)
        os.environ.pop("CURSOR_AGENTS_PROJECTS_DIR", None)
        self._tmp.cleanup()

    def test_keyword_match_and_non_match(self):
        _write_jsonl(
            self.claude_dir / "-Users-me-projects-alpha" / "sess-match.jsonl",
            [
                {"type": "custom-title", "customTitle": "Investigate sqlite lock"},
                {
                    "type": "user",
                    "cwd": "/Users/me/projects/alpha",
                    "timestamp": "2026-12-08T10:00:00Z",
                    "message": {"content": "Debug the sqlite WAL busy timeout"},
                },
                {
                    "type": "assistant",
                    "timestamp": "2026-12-08T10:01:00Z",
                    "message": {"content": [{"type": "text", "text": "Checking sqlite pragmas now."}]},
                },
            ],
        )
        _write_jsonl(
            self.claude_dir / "-Users-me-projects-alpha" / "sess-miss.jsonl",
            [
                {
                    "type": "user",
                    "cwd": "/Users/me/projects/alpha",
                    "timestamp": "2026-12-08T11:00:00Z",
                    "message": {"content": "Refactor CSS grid spacing"},
                },
            ],
        )

        for use_rg in (True, False):
            res = ss.search_sessions(query="sqlite", dirs=self.dirs, use_rg=use_rg)
            self.assertEqual([r["session_id"] for r in res], ["sess-match"])
            self.assertEqual(res[0]["match_count"], 3)  # title + user + assistant
            self.assertEqual(res[0]["title"], "Investigate sqlite lock")
            self.assertEqual(res[0]["project"], "alpha")
            self.assertIsNone(res[0]["host"])

    def test_tool_filter_across_sources_and_missing_tools(self):
        # Claude session with Bash + Read
        _write_jsonl(
            self.claude_dir / "-Users-me-projects-app" / "c-bash.jsonl",
            [
                {
                    "type": "assistant",
                    "cwd": "/Users/me/projects/app",
                    "message": {
                        "content": [
                            {"type": "text", "text": "Deploying migration"},
                            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pytest -q"}},
                            {"type": "tool_use", "id": "t2", "name": "Read", "input": {"file_path": "a.py"}},
                        ]
                    },
                }
            ],
        )
        # Claude session with NO tool calls at all
        _write_jsonl(
            self.claude_dir / "-Users-me-projects-app" / "c-notools.jsonl",
            [
                {
                    "type": "user",
                    "cwd": "/Users/me/projects/app",
                    "message": {"content": "Deploying migration checklist only"},
                }
            ],
        )
        # Cursor session using Shell (mapped to Bash)
        _write_jsonl(
            self.cursor_dir / "projects" / "Users-me-projects-app" / "agent-transcripts" / "cur-1" / "cur-1.jsonl",
            [
                {
                    "role": "assistant",
                    "message": {
                        "content": [
                            {"type": "text", "text": "Deploying migration via Shell"},
                            {"type": "tool_use", "name": "Shell", "input": {"command": "ls -la"}},
                        ]
                    },
                }
            ],
        )
        # Codex session lifting Bash from exec
        _write_jsonl(
            self.codex_dir / "2026" / "12" / "08" / "rollout-codex-1.jsonl",
            [
                {"type": "session_meta", "payload": {"cwd": "/Users/me/projects/app", "session_id": "codex-1"}},
                {
                    "type": "response_item",
                    "payload": {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "Deploying migration in codex"}],
                    },
                },
                {
                    "type": "response_item",
                    "payload": {
                        "type": "custom_tool_call",
                        "name": "exec",
                        "call_id": "call_1",
                        "input": 'await tools.exec_command({cmd:"echo deploying"})',
                    },
                },
            ],
        )

        # Keyword without tool filter hits all 4
        all_hits = ss.search_sessions(query="Deploying migration", dirs=self.dirs, use_rg=False)
        self.assertEqual(
            {r["session_id"] for r in all_hits},
            {"c-bash", "c-notools", "cur-1", "codex-1"},
        )

        # --tool Bash matches Claude Bash, Cursor Shell, Codex exec; skips c-notools
        bash_hits = ss.search_sessions(query="Deploying migration", tools=["Bash"], dirs=self.dirs, use_rg=False)
        self.assertEqual({r["session_id"] for r in bash_hits}, {"c-bash", "cur-1", "codex-1"})

        # --tool Shell matches Cursor raw tool name
        shell_hits = ss.search_sessions(tools=["Shell"], dirs=self.dirs, use_rg=False)
        self.assertEqual([r["session_id"] for r in shell_hits], ["cur-1"])

        # --tool Read matches only c-bash
        read_hits = ss.search_sessions(tools=["Read"], dirs=self.dirs, use_rg=False)
        self.assertEqual([r["session_id"] for r in read_hits], ["c-bash"])

    def test_host_filter_and_missing_host_handling(self):
        _write_jsonl(
            self.claude_dir / "-Users-me-projects-app" / "h-mac.jsonl",
            [
                {
                    "type": "user",
                    "host": "macbook-pro",
                    "cwd": "/Users/me/projects/app",
                    "message": {"content": "Check launchd status"},
                }
            ],
        )
        _write_jsonl(
            self.codex_dir / "rollout-h-desk.jsonl",
            [
                {
                    "type": "session_meta",
                    "payload": {"session_id": "h-desk", "host": "win-desktop", "cwd": "/Users/me/projects/app"},
                },
                {
                    "type": "response_item",
                    "payload": {
                        "type": "message",
                        "role": "user",
                        "content": [{"type": "input_text", "text": "Check launchd status"}],
                    },
                },
            ],
        )
        _write_jsonl(
            self.claude_dir / "-Users-me-projects-app" / "h-none.jsonl",
            [
                {
                    "type": "user",
                    "cwd": "/Users/me/projects/app",
                    "message": {"content": "Check launchd status without host metadata"},
                }
            ],
        )

        # Unfiltered by host: all 3 return, h-none has host=None
        unfiltered = ss.search_sessions(query="launchd", dirs=self.dirs, use_rg=False)
        by_id = {r["session_id"]: r for r in unfiltered}
        self.assertEqual(set(by_id), {"h-mac", "h-desk", "h-none"})
        self.assertEqual(by_id["h-mac"]["host"], "macbook-pro")
        self.assertEqual(by_id["h-desk"]["host"], "win-desktop")
        self.assertIsNone(by_id["h-none"]["host"])

        # --host macbook-pro returns only h-mac
        mac = ss.search_sessions(query="launchd", host="macbook-pro", dirs=self.dirs, use_rg=False)
        self.assertEqual([r["session_id"] for r in mac], ["h-mac"])

        # --host without keyword works too
        desk = ss.search_sessions(host="WIN-DESKTOP", dirs=self.dirs, use_rg=False)
        self.assertEqual([r["session_id"] for r in desk], ["h-desk"])

    def test_subagent_folds_into_parent_and_shares_metadata(self):
        proj = self.claude_dir / "-Users-me-projects-app"
        _write_jsonl(
            proj / "parent-1.jsonl",
            [
                {
                    "type": "user",
                    "host": "macbook",
                    "cwd": "/Users/me/projects/app",
                    "timestamp": "2026-12-08T09:00:00Z",
                    "message": {"content": "Delegate investigation"},
                }
            ],
        )
        _write_jsonl(
            proj / "parent-1" / "subagents" / "agent-sub.jsonl",
            [
                {
                    "type": "assistant",
                    "timestamp": "2026-12-08T09:05:00Z",
                    "message": {
                        "content": [
                            {"type": "text", "text": "Found unique_needle_token in worker log"},
                            {"type": "tool_use", "id": "s1", "name": "Grep", "input": {"pattern": "unique_needle_token"}},
                        ]
                    },
                }
            ],
        )

        for use_rg in (True, False):
            res = ss.search_sessions(
                query="unique_needle_token",
                host="macbook",
                tools=["Grep"],
                dirs=self.dirs,
                use_rg=use_rg,
            )
            self.assertEqual(len(res), 1)
            self.assertEqual(res[0]["session_id"], "parent-1")
            self.assertEqual(res[0]["host"], "macbook")
            self.assertIn("Grep", res[0]["tools"])

    def test_malformed_lines_and_secret_redaction(self):
        fake_ghp = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2"
        _write_jsonl(
            self.claude_dir / "-Users-me-projects-app" / "messy.jsonl",
            [
                "{broken json line",
                {"type": "user", "message": {"content": f"Token leak marker {fake_ghp} in output"}},
            ],
        )
        res = ss.search_sessions(query="Token leak marker", dirs=self.dirs, use_rg=False)
        self.assertEqual(len(res), 1)
        self.assertNotIn("ghp_", res[0]["snippets"][0])
        self.assertIn("[REDACTED]", res[0]["snippets"][0])

    def test_cli_via_agt_and_shim_with_json_and_errors(self):
        _write_jsonl(
            self.claude_dir / "-Users-me-projects-demo" / "cli-1.jsonl",
            [
                {
                    "type": "user",
                    "host": "mbp",
                    "cwd": "/Users/me/projects/demo",
                    "message": {"content": "Check canary_phrase here"},
                }
            ],
        )
        env = os.environ.copy()
        env.pop("AGT_TEST_MODE", None)

        # End-to-end via agt sessions search --json
        proc = subprocess.run(
            [
                str(ROOT / "agt" / "agt"),
                "sessions",
                "search",
                "canary_phrase",
                "--host",
                "mbp",
                "--claude-dir",
                str(self.claude_dir),
                "--cursor-dir",
                str(self.cursor_dir),
                "--cursor-agents-dir",
                str(self.agents_dir),
                "--codex-dir",
                str(self.codex_dir),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["query"], "canary_phrase")
        self.assertEqual([s["session_id"] for s in data["sessions"]], ["cli-1"])

        # Shim with no matches exits 0 cleanly
        miss = subprocess.run(
            [
                str(ROOT / "shims" / "session-search"),
                "nonexistent_xyz_phrase",
                "--claude-dir",
                str(self.claude_dir),
                "--cursor-dir",
                str(self.cursor_dir),
                "--cursor-agents-dir",
                str(self.agents_dir),
                "--codex-dir",
                str(self.codex_dir),
            ],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(miss.returncode, 0, miss.stderr)
        self.assertIn("No matching sessions.", miss.stdout)

        # Missing query and filters exits 2
        bad = subprocess.run([str(SESSION_SEARCH_PATH)], capture_output=True, text=True, check=False)
        self.assertEqual(bad.returncode, 2)

        # Invalid regex or unknown source exits 2
        bad_re = subprocess.run([str(SESSION_SEARCH_PATH), "[unclosed", "--regex"], capture_output=True, text=True, check=False)
        self.assertEqual(bad_re.returncode, 2)
        bad_src = subprocess.run([str(SESSION_SEARCH_PATH), "x", "--source", "bogus"], capture_output=True, text=True, check=False)
        self.assertEqual(bad_src.returncode, 2)

    def test_regex_case_sensitive_source_project_top_and_custom_path(self):
        _write_jsonl(
            self.claude_dir / "-Users-me-projects-alpha" / "s1.jsonl",
            [{"type": "user", "cwd": "/Users/me/projects/alpha", "message": {"content": "ErrorCode_42 happened twice ErrorCode_42"}}],
        )
        _write_jsonl(
            self.claude_dir / "-Users-me-projects-beta" / "s2.jsonl",
            [{"type": "user", "cwd": "/Users/me/projects/beta", "message": {"content": "errorcode_42 lowercase"}}],
        )
        _write_jsonl(
            self.cursor_dir / "projects" / "Users-me-projects-alpha" / "agent-transcripts" / "s3" / "s3.jsonl",
            [{"role": "user", "message": {"content": "ErrorCode_99 in cursor"}}],
        )

        # Case-sensitive matches only s1
        cs = ss.search_sessions(query="ErrorCode_42", case_sensitive=True, dirs=self.dirs, use_rg=False)
        self.assertEqual([r["session_id"] for r in cs], ["s1"])
        self.assertEqual(cs[0]["match_count"], 2)

        # Regex + project filter
        rx = ss.search_sessions(query=r"ErrorCode_\d+", is_regex=True, project="alpha", dirs=self.dirs)
        self.assertEqual({r["session_id"] for r in rx}, {"s1", "s3"})

        # Source filter + top=1
        src_only = ss.search_sessions(query=r"ErrorCode_\d+", is_regex=True, sources=["claude"], top=1, dirs=self.dirs)
        self.assertEqual(len(src_only), 1)
        self.assertEqual(src_only[0]["source"], "claude")

        # Custom --path on single Cursor transcript file
        single = self.cursor_dir / "projects" / "Users-me-projects-alpha" / "agent-transcripts" / "s3" / "s3.jsonl"
        custom = ss.search_sessions(query="ErrorCode_99", custom_path=single)
        self.assertEqual([r["session_id"] for r in custom], ["s3"])
        self.assertEqual(custom[0]["source"], "cursor")

    def test_agents_kind_ignores_later_classic_style_file(self):
        sid = "0b8d0ee4-0712-4031-b302-9baee52bc02c"
        agents = (
            self.agents_dir / "Users-tjdsneto-cursor-0080-ws" / "agent-transcripts" / sid / f"{sid}.jsonl"
        )
        wrong = (
            self.cursor_dir / "Users-tjdsneto-cursor-0080-ws" / "agent-transcripts" / sid / f"{sid}.jsonl"
        )
        _write_jsonl(agents, [{"role": "user", "message": {"content": "GLASS-0080 seed"}}])
        _write_jsonl(wrong, [{"role": "user", "message": {"content": "resume-only GLASS-0080"}}])
        self.registry.write_text(
            json.dumps({
                "version": 1,
                "sessions": [{"session_id": sid, "agent_type": "cursor", "cursor_chat_kind": "agents"}],
            }),
            encoding="utf-8",
        )
        hits = ss.search_sessions(query="GLASS-0080", sources=["cursor"], dirs=self.dirs, use_rg=False)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["paths"], [str(agents)])
        self.assertEqual(hits[0]["store"], "agents")
        self.assertNotIn(str(wrong), hits[0]["paths"])

    def test_agents_kind_survives_after_the_row_is_archived(self):
        sid = "0b8d0ee4-0712-4031-b302-9baee52bc02c"
        agents = (
            self.agents_dir / "Users-tjdsneto-cursor-0080-ws" / "agent-transcripts" / sid / f"{sid}.jsonl"
        )
        wrong = (
            self.cursor_dir / "Users-tjdsneto-cursor-0080-ws" / "agent-transcripts" / sid / f"{sid}.jsonl"
        )
        _write_jsonl(agents, [{"role": "user", "message": {"content": "GLASS-0080 seed"}}])
        _write_jsonl(wrong, [{"role": "user", "message": {"content": "resume-only GLASS-0080"}}])
        archive = self.registry.with_name("archive.jsonl")
        archive.write_text(
            json.dumps({
                "archived_at": "2026-12-21T19:47:50+00:00",
                "reason": "unregister",
                "session": {
                    "session_id": sid,
                    "agent_type": "cursor",
                    "cursor_chat_kind": "agents",
                },
            })
            + "\n",
            encoding="utf-8",
        )
        hits = ss.search_sessions(query="GLASS-0080", sources=["cursor"], dirs=self.dirs, use_rg=False)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["paths"], [str(agents)])
        self.assertNotIn(str(wrong), hits[0]["paths"])

    def test_untyped_row_still_finds_agents_jsonl(self):
        sid = "0b8d0ee4-0712-4031-b302-9baee52bc02c"
        agents = (
            self.agents_dir / "Users-tjdsneto-cursor-0080-ws" / "agent-transcripts" / sid / f"{sid}.jsonl"
        )
        _write_jsonl(agents, [{"role": "user", "message": {"content": "GLASS-0080 seed"}}])
        hits = ss.search_sessions(query="GLASS-0080", sources=["cursor"], dirs=self.dirs, use_rg=False)
        self.assertEqual([h["session_id"] for h in hits], [sid])
        self.assertEqual(hits[0]["paths"], [str(agents)])

    def test_table_prints_the_path_used(self):
        sid = "0b8d0ee4-0712-4031-b302-9baee52bc02c"
        agents = (
            self.agents_dir / "Users-tjdsneto-cursor-0080-ws" / "agent-transcripts" / sid / f"{sid}.jsonl"
        )
        _write_jsonl(agents, [{"role": "user", "message": {"content": "GLASS-0080 seed"}}])
        self.registry.write_text(
            json.dumps({
                "version": 1,
                "sessions": [{"session_id": sid, "agent_type": "cursor", "cursor_chat_kind": "agents"}],
            }),
            encoding="utf-8",
        )
        hits = ss.search_sessions(query="GLASS-0080", sources=["cursor"], dirs=self.dirs, use_rg=False)
        table = ss._render_table(hits)
        self.assertIn(str(agents), table)
        self.assertIn("path (agents)", table)


if __name__ == "__main__":
    unittest.main()
