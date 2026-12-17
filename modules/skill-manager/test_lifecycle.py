"""Lifecycle kind (scaffold / knowledge / taste): data file contract and payload annotation."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build
import lifecycle


def write(path: Path, data) -> Path:
    path.write_text(data if isinstance(data, str) else json.dumps(data))
    return path


class RealDataFile(unittest.TestCase):
    def test_shipped_file_loads(self):
        table = lifecycle.load(lifecycle.DATA)
        self.assertTrue(table, "data/lifecycle.json has no entries")
        for name, entry in table.items():
            self.assertIn(entry["kind"], lifecycle.KINDS, name)
            self.assertTrue(entry["why"].strip(), name)


class Validation(unittest.TestCase):
    def load_text(self, text: str):
        with tempfile.TemporaryDirectory() as tmp:
            return lifecycle.load(write(Path(tmp) / "lifecycle.json", text))

    def assert_rejected(self, text: str, fragment: str):
        with self.assertRaises(lifecycle.LifecycleError) as ctx:
            self.load_text(text)
        self.assertIn(fragment, str(ctx.exception))

    def test_rejects_kind_outside_the_three(self):
        self.assert_rejected(
            json.dumps({"skills": {"demo": {"kind": "crutch", "why": "x"}}}),
            "demo: kind 'crutch'",
        )

    def test_rejects_entry_without_why(self):
        self.assert_rejected(json.dumps({"skills": {"demo": {"kind": "taste"}}}), "demo: missing why")
        self.assert_rejected(
            json.dumps({"skills": {"demo": {"kind": "taste", "why": "  "}}}), "demo: missing why"
        )

    def test_rejects_skill_with_two_kinds_as_a_list(self):
        self.assert_rejected(
            json.dumps({"skills": {"demo": {"kind": ["scaffold", "taste"], "why": "x"}}}),
            "demo: one kind per skill",
        )

    def test_rejects_skill_listed_twice(self):
        text = (
            '{"skills": {"demo": {"kind": "scaffold", "why": "a"},'
            ' "demo": {"kind": "taste", "why": "b"}}}'
        )
        self.assert_rejected(text, "demo: listed twice")

    def test_reports_every_problem_at_once(self):
        text = json.dumps(
            {"skills": {"a": {"kind": "nope", "why": "x"}, "b": {"kind": "taste"}}}
        )
        with self.assertRaises(lifecycle.LifecycleError) as ctx:
            self.load_text(text)
        self.assertIn("a: kind 'nope'", str(ctx.exception))
        self.assertIn("b: missing why", str(ctx.exception))

    def test_pending_needs_the_doubt_written(self):
        self.assert_rejected(
            json.dumps({"skills": {}, "pending": {"demo": "  "}}), "demo: pending without the doubt"
        )

    def test_rejects_skill_both_classified_and_pending(self):
        self.assert_rejected(
            json.dumps(
                {"skills": {"demo": {"kind": "taste", "why": "x"}}, "pending": {"demo": "taste or scaffold?"}}
            ),
            "demo: both classified and pending",
        )


class Coverage(unittest.TestCase):
    """`lifecycle.py coverage` is the 0129 check: installed skills with no kind and not pending."""

    def test_counts_missing_pending_and_kinds(self):
        table = {"a": {"kind": "scaffold", "why": "x"}, "gone": {"kind": "taste", "why": "y"}}
        report = lifecycle.coverage(["a", "b", "c"], table, {"b": "doubt"})
        self.assertEqual(report["classified"], 1)
        self.assertEqual(report["pending"], ["b"])
        self.assertEqual(report["missing"], ["c"])
        self.assertEqual(report["kinds"], {"scaffold": 1, "knowledge": 0, "taste": 0})

    def test_cli_exits_non_zero_when_a_skill_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inv = write(root / "inventory.json", {"skills": [{"name": "a"}, {"name": "b"}]})
            data = write(root / "lifecycle.json", {"skills": {"a": {"kind": "taste", "why": "x"}}})
            self.assertEqual(lifecycle.main(["coverage", "--inventory", str(inv), "--data", str(data)]), 1)
            write(data, {"skills": {"a": {"kind": "taste", "why": "x"}}, "pending": {"b": "doubt"}})
            self.assertEqual(lifecycle.main(["coverage", "--inventory", str(inv), "--data", str(data)]), 0)


class PayloadContract(unittest.TestCase):
    """build.merge_payload carries kind and why; a skill with no entry is `unknown`."""

    def test_app_data_has_kind_why_and_unknown(self):
        names = ["scaf", "know", "tast", "nobody"]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            write(out / "inventory.json", {"skills": [{"name": n, "description": n} for n in names]})
            write(
                out / "functional-groups.json",
                {"groups": [{"id": "g", "skills": names}], "by_name": {n: "g" for n in names}},
            )
            data = write(
                out / "lifecycle.json",
                {
                    "skills": {
                        "scaf": {"kind": "scaffold", "why": "model forgot to plan"},
                        "know": {"kind": "knowledge", "why": "private CLI"},
                        "tast": {"kind": "taste", "why": "Tiago's style"},
                        "not-installed": {"kind": "taste", "why": "absent here"},
                    }
                },
            )
            with mock.patch.object(build, "OUT", out), mock.patch.object(build, "LIFECYCLE", data):
                payload = build.merge_payload()

        by_name = {s["name"]: s["lifecycle"] for s in payload["skills"]}
        self.assertEqual(by_name["scaf"], {"kind": "scaffold", "why": "model forgot to plan"})
        self.assertEqual(by_name["know"], {"kind": "knowledge", "why": "private CLI"})
        self.assertEqual(by_name["tast"], {"kind": "taste", "why": "Tiago's style"})
        self.assertEqual(by_name["nobody"], {"kind": "unknown", "why": None})
        self.assertEqual(
            [k["id"] for k in payload["lifecycle_kinds"]],
            ["scaffold", "knowledge", "taste", "unknown"],
        )
        self.assertEqual(payload["lifecycle_not_present"], ["not-installed"])


if __name__ == "__main__":
    unittest.main()
