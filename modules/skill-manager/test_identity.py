"""Fixture tests: explicit identity registry + tree revision compare (read-only)."""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import identity
import inventory
import skill_fs


def _write_skill(root: Path, skill_body: str = "---\nname: conversation\n---\nbody\n", **files: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "SKILL.md").write_text(skill_body, encoding="utf-8")
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return root


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class IdentityRegistry(unittest.TestCase):
    def test_explicit_id_stable_across_revisions_with_origin_and_dest_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            origin_v1 = _write_skill(
                base / "pkg-a" / "skills" / "conversation",
                "---\nname: conversation\n---\nv1\n",
                **{"references/a.md": "ref-v1", "scripts/check": "#!/bin/sh\necho v1\n"},
            )
            origin_v2 = _write_skill(
                base / "pkg-a" / "skills" / "conversation-v2-copy",
                "---\nname: conversation\n---\nv2\n",
                **{"references/a.md": "ref-v2", "scripts/check": "#!/bin/sh\necho v2\n"},
            )
            dest = _write_skill(
                base / "harness" / "conversation",
                "---\nname: conversation\n---\nv1\n",
                **{"references/a.md": "ref-v1"},
            )
            other_origin = _write_skill(
                base / "pkg-b" / "skills" / "conversation",
                "---\nname: conversation\n---\nother\n",
            )
            unknown = _write_skill(
                base / "stray" / "conversation",
                "---\nname: conversation\n---\nstray\n",
            )

            data = {
                "version": 1,
                "entries": [
                    {
                        "id": "pkg-a/skills/conversation",
                        "display_name": "conversation",
                        "origin": {
                            "kind": "path",
                            "package": "pkg-a",
                            "subdir": str(origin_v1),
                        },
                        "destinations": [
                            {
                                "harness": "Cursor",
                                "profile": "user",
                                "path": str(dest),
                            }
                        ],
                    },
                    {
                        "id": "pkg-b/skills/conversation",
                        "display_name": "conversation",
                        "origin": {
                            "kind": "path",
                            "package": "pkg-b",
                            "subdir": str(other_origin),
                        },
                        "destinations": [],
                    },
                ],
            }
            reg = identity.registry_from_dict(data)

            # Same logical id before/after content change at the linked origin path:
            # identity is the registry key, not a content hash.
            self.assertEqual(reg.get("pkg-a/skills/conversation").id, "pkg-a/skills/conversation")
            entry = reg.get("pkg-a/skills/conversation")
            self.assertEqual(entry.origin.package, "pkg-a")
            self.assertEqual(entry.origin.subdir, str(origin_v1))
            self.assertEqual(reg.match_path(dest).id, "pkg-a/skills/conversation")

            # Two origins, same basename → distinct ids.
            self.assertNotEqual(
                reg.get("pkg-a/skills/conversation").id,
                reg.get("pkg-b/skills/conversation").id,
            )
            self.assertEqual(reg.get("pkg-a/skills/conversation").display_name, "conversation")
            self.assertEqual(reg.get("pkg-b/skills/conversation").display_name, "conversation")

            # Unknown occurrence: no managed link.
            self.assertIsNone(reg.match_path(unknown))

            # Revising content does not rename the id (still the registry key).
            # Point origin at v2 path while keeping the same id string.
            data["entries"][0]["origin"]["subdir"] = str(origin_v2)
            reg2 = identity.registry_from_dict(data)
            self.assertEqual(reg2.get("pkg-a/skills/conversation").id, "pkg-a/skills/conversation")
            self.assertEqual(reg2.get("pkg-a/skills/conversation").origin.subdir, str(origin_v2))


class TreeFingerprint(unittest.TestCase):
    def test_asset_change_shifts_digest_with_same_skill_md(self):
        skill_body = "---\nname: conversation\n---\nsame skill\n"
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            a = _write_skill(
                base / "a",
                skill_body,
                **{"references/known-ground.md": "ground-a", "scripts/check": "echo a\n"},
            )
            b = _write_skill(
                base / "b",
                skill_body,
                **{"references/known-ground.md": "ground-b", "scripts/check": "echo a\n"},
            )
            fp_a = skill_fs.tree_fingerprint(a, enforce_allowlist=False)
            fp_b = skill_fs.tree_fingerprint(b, enforce_allowlist=False)
            self.assertTrue(fp_a["sufficient"])
            self.assertTrue(fp_b["sufficient"])
            self.assertEqual(skill_fs.skill_md_sha(a), skill_fs.skill_md_sha(b))
            self.assertNotEqual(fp_a["digest"], fp_b["digest"])
            diff = skill_fs.compare_trees(fp_a, fp_b)
            self.assertEqual(diff["evidence"], "sufficient")
            self.assertFalse(diff["equivalent"])
            self.assertIn("references/known-ground.md", diff["diverging"])

    def test_coverage_documents_symlinks_and_skips(self):
        cov = skill_fs.TREE_COVERAGE
        self.assertIn("symlinks that resolve to files (hashed by target content)", cov["includes"])
        self.assertIn(".git", cov["skips_dirs"])
        self.assertIn("*.pyc", cov["skips_files"])
        self.assertEqual(cov["symlink_dirs"], "not descended")
        self.assertIn("complete readable tree", cov["equivalence_requires"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "skill"
            root.mkdir()
            (root / "SKILL.md").write_text("---\nname: x\n---\n", encoding="utf-8")
            target = root / "real.md"
            target.write_text("payload\n", encoding="utf-8")
            (root / "link.md").symlink_to(target)
            (root / ".hidden").write_text("skip\n", encoding="utf-8")
            (root / "ignore.pyc").write_text("skip\n", encoding="utf-8")
            nested = root / "node_modules" / "pkg"
            nested.mkdir(parents=True)
            (nested / "x.js").write_text("skip\n", encoding="utf-8")

            fp = skill_fs.tree_fingerprint(root, enforce_allowlist=False)
            paths = {f["path"] for f in fp["files"]}
            self.assertIn("SKILL.md", paths)
            self.assertIn("real.md", paths)
            self.assertIn("link.md", paths)
            self.assertNotIn(".hidden", paths)
            self.assertNotIn("ignore.pyc", paths)
            self.assertTrue(all(not p.startswith("node_modules/") for p in paths))
            link_row = next(f for f in fp["files"] if f["path"] == "link.md")
            self.assertTrue(link_row["symlink"])
            self.assertEqual(link_row["sha256"], hashlib.sha256(b"payload\n").hexdigest())

    def test_incomplete_or_unreadable_is_insufficient_for_equivalence(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            good = _write_skill(base / "good", **{"a.md": "ok\n"})
            bad = _write_skill(base / "bad", **{"a.md": "ok\n"})
            dangling = bad / "missing-link.md"
            dangling.symlink_to(bad / "does-not-exist.md")

            fp_good = skill_fs.tree_fingerprint(good, enforce_allowlist=False)
            fp_bad = skill_fs.tree_fingerprint(bad, enforce_allowlist=False)
            self.assertTrue(fp_good["sufficient"])
            self.assertFalse(fp_bad["sufficient"])
            self.assertIn("missing-link.md", fp_bad["unreadable"])

            diff = skill_fs.compare_trees(fp_good, fp_bad)
            self.assertEqual(diff["evidence"], "insufficient")
            self.assertFalse(diff["equivalent"])

            # Truncation: temporarily lower MAX_FILES.
            original = skill_fs.MAX_FILES
            try:
                skill_fs.MAX_FILES = 1
                many = _write_skill(
                    base / "many",
                    **{"a.md": "1\n", "b.md": "2\n", "c.md": "3\n"},
                )
                fp_trunc = skill_fs.tree_fingerprint(many, enforce_allowlist=False)
                self.assertTrue(fp_trunc["truncated"])
                self.assertFalse(fp_trunc["sufficient"])
                diff2 = skill_fs.compare_trees(fp_good, fp_trunc)
                self.assertEqual(diff2["evidence"], "insufficient")
                self.assertFalse(diff2["equivalent"])
            finally:
                skill_fs.MAX_FILES = original


class InventoryIdentity(unittest.TestCase):
    def test_replicas_equal_each_other_differ_from_canonical_with_path_diff(self):
        skill_canon = "---\nname: conversation\n---\ncanonical\n"
        skill_stale = "---\nname: conversation\n---\nstale replica\n"
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            tools = base / "agent-tools"
            canon = _write_skill(
                tools / "skills" / "conversation",
                skill_canon,
                **{
                    "CORE.md": "core-new\n",
                    "references/known-ground.md": "ground\n",
                    "scripts/check-density": "#!/bin/sh\necho new\n",
                },
            )
            # Two Hermes-like replicas: identical to each other, behind canonical.
            r1 = _write_skill(
                base / "hermes" / "claude-code-imports" / "conversation",
                skill_stale,
                **{"CORE.md": "core-old\n", "references/known-ground.md": "ground-old\n"},
            )
            r2 = _write_skill(
                base / "hermes" / "cursor-imports" / "conversation",
                skill_stale,
                **{"CORE.md": "core-old\n", "references/known-ground.md": "ground-old\n"},
            )
            # Unmanaged stray with same basename.
            stray = _write_skill(
                base / "somewhere" / "conversation",
                skill_stale,
                **{"CORE.md": "core-old\n"},
            )

            reg = identity.registry_from_dict(
                {
                    "version": 1,
                    "entries": [
                        {
                            "id": "agent-tools/skills/conversation",
                            "display_name": "conversation",
                            "origin": {
                                "kind": "repo",
                                "package": "agent-tools",
                                "subdir": "skills/conversation",
                            },
                            "destinations": [
                                {
                                    "harness": "Hermes",
                                    "profile": "claude-code-imports",
                                    "path": str(r1),
                                },
                                {
                                    "harness": "Hermes",
                                    "profile": "cursor-imports",
                                    "path": str(r2),
                                },
                            ],
                        }
                    ],
                }
            )

            # Snapshot fixture destinations before enrich (must stay byte-identical).
            before = {
                p: {f: (p / f).read_bytes() for f in ("SKILL.md", "CORE.md")}
                for p in (canon, r1, r2, stray)
            }
            # references differ between canon and replicas — include those files.
            before[canon]["references/known-ground.md"] = (
                canon / "references" / "known-ground.md"
            ).read_bytes()
            before[r1]["references/known-ground.md"] = (
                r1 / "references" / "known-ground.md"
            ).read_bytes()
            before[r2]["references/known-ground.md"] = (
                r2 / "references" / "known-ground.md"
            ).read_bytes()

            skills = [
                {
                    "name": "conversation",
                    "description": "test",
                    "occurrences": [
                        {
                            "surface": "Hermes",
                            "origin": "claude-code-imports",
                            "status": "ok",
                            "path": str(r1 / "SKILL.md"),
                            "canonical": str((r1 / "SKILL.md").resolve()),
                            "hash": _sha(skill_stale),
                        },
                        {
                            "surface": "Hermes",
                            "origin": "cursor-imports",
                            "status": "ok",
                            "path": str(r2 / "SKILL.md"),
                            "canonical": str((r2 / "SKILL.md").resolve()),
                            "hash": _sha(skill_stale),
                        },
                        {
                            "surface": "Other",
                            "origin": "stray",
                            "status": "ok",
                            "path": str(stray / "SKILL.md"),
                            "canonical": str((stray / "SKILL.md").resolve()),
                            "hash": _sha(skill_stale),
                        },
                    ],
                }
            ]

            inventory.enrich_provenance(
                skills,
                registry=reg,
                agent_tools_root=tools,
                enforce_allowlist=False,
            )
            prov = skills[0]["provenance"]

            # Provenance shape stays compatible.
            self.assertIn("proposed_canonical", prov)
            self.assertIn("vs_canonical", prov)
            self.assertIn("content_variants", prov)
            self.assertIn("destinations", prov)
            self.assertIn("note", prov)

            self.assertEqual(prov["identity"]["id"], "agent-tools/skills/conversation")
            self.assertEqual(prov["identity"]["origin"]["package"], "agent-tools")
            self.assertEqual(prov["identity"]["origin"]["subdir"], "skills/conversation")

            by_path = {d["path"]: d for d in prov["destinations"]}
            d1 = by_path[str(r1)]
            d2 = by_path[str(r2)]
            d_stray = by_path[str(stray)]

            self.assertTrue(d1["managed"])
            self.assertTrue(d2["managed"])
            self.assertFalse(d_stray["managed"])
            self.assertIsNone(d_stray["identity_id"])
            self.assertEqual(d1["harness"], "Hermes")
            self.assertEqual(d1["profile"], "claude-code-imports")
            self.assertEqual(d2["profile"], "cursor-imports")

            # Replicas match each other.
            self.assertEqual(d1["skill_sha256"], d2["skill_sha256"])
            self.assertEqual(d1["tree_digest16"], d2["tree_digest16"])
            # Differ from canonical revision.
            self.assertEqual(d1["vs_canonical"], "stale")
            self.assertEqual(d2["vs_canonical"], "stale")
            self.assertNotEqual(
                d1["skill_sha256"], prov["proposed_canonical"]["skill_sha256"]
            )

            # Missing / diverging paths vs canonical.
            self.assertIn("scripts/check-density", d1["tree_diff"]["missing"])
            self.assertTrue(
                "CORE.md" in d1["tree_diff"]["diverging"]
                or "references/known-ground.md" in d1["tree_diff"]["diverging"]
            )

            # Inventory enrich did not modify fixture destinations.
            for p, files in before.items():
                for rel, raw in files.items():
                    self.assertEqual((p / rel).read_bytes(), raw)

            self.assertEqual(prov["unmanaged_destination_count"], 1)
            self.assertEqual(prov["vs_canonical"], "stale")


class TreeCoverageExport(unittest.TestCase):
    def test_coverage_constant_is_json_serializable(self):
        json.dumps(skill_fs.TREE_COVERAGE)


if __name__ == "__main__":
    unittest.main()
