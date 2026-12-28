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



def _sha(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class PrefixedSkills(unittest.TestCase):
    """agt skills installs a skill as <prefix>:<name>: a link, or a generated folder with a marker."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.tools = Path(tempfile.mkdtemp())
        self.src = self.tools / "skills" / "kept"
        self.src.mkdir(parents=True)
        (self.src / "SKILL.md").write_text("---\nname: kept\ndescription: d\n---\nbody\n")

    def generated(self, built_from=None):
        folder = self.base / "agt:kept"
        folder.mkdir()
        (folder / "SKILL.md").write_text("---\nname: agt:kept\ndescription: d\n---\nbody\n")
        marker = {"source": str(self.src), "skill_md_sha256": built_from or _sha(self.src / "SKILL.md"), "entries": []}
        (folder / ".agt-source").write_text(json.dumps(marker))
        return folder

    def walk(self):
        occurrences, _ = inventory.walk_skills([(self.base, "Codex", ".codex/skills", "disponível")])
        return occurrences

    def test_generated_folder_reports_its_source(self):
        self.generated()
        [o] = self.walk()
        self.assertEqual(o["name"], "kept")
        self.assertEqual(o["canonical"], str((self.src / "SKILL.md").resolve()))
        self.assertEqual(o["hash"], _sha(self.src / "SKILL.md"))
        self.assertIn("name: kept", o["excerpt"])

    def test_stale_generated_folder_keeps_the_hash_it_was_built_from(self):
        self.generated(built_from="0" * 64)
        [o] = self.walk()
        self.assertEqual(o["hash"], "0" * 64)

    def test_prefixed_link_keeps_source_name(self):
        (self.src / "SKILL.md").write_text("---\ndescription: d\n---\nbody\n")
        (self.base / "agt:kept").symlink_to(self.src)
        [o] = self.walk()
        self.assertEqual(o["name"], "kept")

    def provenance(self, name, occurrences=()):
        import identity
        skills = [{"name": name, "occurrences": list(occurrences)}]
        inventory.enrich_provenance(skills, registry=identity.IdentityRegistry(version=1, entries=[]),
                                    agent_tools_root=self.tools, enforce_allowlist=False)
        return skills[0]["provenance"]

    def test_prefixed_name_proposes_its_source(self):
        found = self.provenance("agt:kept")["proposed_canonical"]
        self.assertEqual(found["path"], str(self.src.resolve()))
        self.assertEqual(self.provenance("agt-kept")["proposed_canonical"]["path"], str(self.src.resolve()))
        self.assertIsNone(self.provenance("agt:missing")["proposed_canonical"])

    def test_current_generated_folder_is_current_against_its_source(self):
        self.generated()
        prov = self.provenance("kept", self.walk())
        self.assertEqual([d["vs_canonical"] for d in prov["destinations"]], ["current"])

    def test_grouped_family_source_proposes_canonical(self):
        grouped = self.tools / "skills" / "meta" / "grouped"
        grouped.mkdir(parents=True)
        (grouped / "SKILL.md").write_text("---\nname: grouped\ndescription: d\n---\nbody\n")
        found = self.provenance("agt:grouped")["proposed_canonical"]
        self.assertIsNotNone(found)
        self.assertEqual(found["path"], str(grouped.resolve()))


if __name__ == "__main__":
    unittest.main()
