"""Fixture tests for multi-harness actions — no live uninstall."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import actions


class ActionsDryRun(unittest.TestCase):
    def test_locate_reports_missing_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_roots = [
                ("cursor", root / "cursor"),
                ("codex", root / "codex"),
            ]
            with mock.patch.object(actions, "HARNESS_SKILL_ROOTS", fake_roots):
                hits = actions.find_hits("nope", "locate")
            self.assertEqual(len(hits), 2)
            self.assertTrue(all(h.kind == "missing" for h in hits))

    def test_uninstall_plan_unlinks_symlink_skips_adapted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cursor = root / "cursor"
            hermes = root / "hermes"
            cursor.mkdir()
            hermes.mkdir()
            canonical = root / "canonical" / "demo"
            canonical.mkdir(parents=True)
            (canonical / "SKILL.md").write_text("---\nname: demo\n---\nplain skill\n")
            link = cursor / "demo"
            link.symlink_to(canonical)
            adapted = hermes / "demo"
            adapted.mkdir()
            (adapted / "SKILL.md").write_text(
                "---\nname: demo\n---\nAdapted from upstream for Hermes.\n"
            )
            fake_roots = [("cursor", cursor), ("hermes", hermes)]
            with mock.patch.object(actions, "HARNESS_SKILL_ROOTS", fake_roots):
                with mock.patch.object(actions, "HOME", root):
                    hits = actions.find_hits("demo", "uninstall")
            by_harness = {h.harness: h for h in hits if h.kind != "missing"}
            self.assertEqual(by_harness["cursor"].proposed_action, "unlink")
            self.assertEqual(by_harness["hermes"].proposed_action, "skip-confirm")
            self.assertTrue(by_harness["hermes"].adapted_fork)

    def test_cli_dry_run_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_roots = [("cursor", root / "cursor")]
            with mock.patch.object(actions, "HARNESS_SKILL_ROOTS", fake_roots):
                with mock.patch.object(actions, "HOME", root):
                    code = actions.main(["uninstall", "ghost"])
            self.assertEqual(code, 0)


class YamlLite(unittest.TestCase):
    def test_frontmatter_fallback(self):
        from yaml_lite import frontmatter_fallback, load_skill_frontmatter

        meta = frontmatter_fallback("name: foo\ndescription: bar baz\n")
        self.assertEqual(meta["name"], "foo")
        self.assertEqual(meta["description"], "bar baz")
        multi, warn = load_skill_frontmatter(
            "name: tray-cli\ndescription: Helps people use the tray CLI\n  for inboxes and items.\n"
        )
        self.assertIsNone(warn)
        self.assertEqual(multi["name"], "tray-cli")
        self.assertIn("inboxes", multi["description"])


if __name__ == "__main__":
    unittest.main()
