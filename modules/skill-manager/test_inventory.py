"""Tests for inventory.py's plugin location: a plugin from a local-directory marketplace."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import inventory  # noqa: E402


class DirectoryPluginSource(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        (self.home / ".claude" / "plugins").mkdir(parents=True)
        self.market = self.home / "repo" / "ai" / "claude"
        (self.market / ".claude-plugin").mkdir(parents=True)
        (self.market / "plugins" / "tn" / "skills" / "create-pr").mkdir(parents=True)
        self.write_known({"local": {"source": {"source": "directory", "path": str(self.market)}},
                          "remote": {"source": {"source": "github", "repo": "o/r"}}})
        self.write_manifest([{"name": "tn", "source": "./plugins/tn"},
                             {"name": "gone", "source": "./plugins/gone"},
                             {"name": "obj", "source": {"source": "github", "repo": "o/r"}}])

    def write_known(self, data):
        (self.home / ".claude" / "plugins" / "known_marketplaces.json").write_text(json.dumps(data))

    def write_manifest(self, plugins):
        (self.market / ".claude-plugin" / "marketplace.json").write_text(json.dumps({"name": "local", "plugins": plugins}))

    def test_local_directory_plugin_resolves_to_its_source_folder(self):
        found = inventory.directory_plugin_source("tn@local", self.home)
        self.assertEqual(found, (self.market / "plugins" / "tn").resolve())

    def test_non_directory_marketplace_keeps_the_cache(self):
        self.assertIsNone(inventory.directory_plugin_source("tn@remote", self.home))

    def test_unknown_marketplace_or_plugin_keeps_the_cache(self):
        self.assertIsNone(inventory.directory_plugin_source("tn@nowhere", self.home))
        self.assertIsNone(inventory.directory_plugin_source("other@local", self.home))

    def test_missing_folder_or_object_source_keeps_the_cache(self):
        self.assertIsNone(inventory.directory_plugin_source("gone@local", self.home))
        self.assertIsNone(inventory.directory_plugin_source("obj@local", self.home))

    def test_broken_files_keep_the_cache(self):
        (self.market / ".claude-plugin" / "marketplace.json").write_text("{")
        self.assertIsNone(inventory.directory_plugin_source("tn@local", self.home))
        (self.home / ".claude" / "plugins" / "known_marketplaces.json").unlink()
        self.assertIsNone(inventory.directory_plugin_source("tn@local", self.home))


class WalkSkipsTrash(unittest.TestCase):
    def test_a_removed_skill_in_the_trash_is_not_listed(self):
        # Claude Code moves a removed skill to <skills>/.trash/<id>/<name>/ and no longer loads it.
        base = Path(tempfile.mkdtemp())
        for rel in ("kept", ".trash/1796403367132-abc/removed"):
            (base / rel).mkdir(parents=True)
            (base / rel / "SKILL.md").write_text(f"---\nname: {Path(rel).name}\ndescription: d\n---\nbody\n")
        occurrences, _ = inventory.walk_skills([(base, "Claude Code", ".claude/skills", "disponível")])
        self.assertEqual([o["name"] for o in occurrences], ["kept"])


if __name__ == "__main__":
    unittest.main()
