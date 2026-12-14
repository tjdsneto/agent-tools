#!/usr/bin/env python3
"""Tests for the `park` CLI. Run: python3 modules/park/tests/test_park.py -v

Every test runs against a temp HOME and a temp park home, never the real store.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parent.parent
ROOT = MODULE.parent.parent
PARK = str(MODULE / "bin" / "park")
STORE_VARS = ("PARK_STORE", "AGT_PARK_HOME", "XDG_CONFIG_HOME")


class ParkTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tmpdir.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.park_home = self.tmp / "park-home"
        self.store = self.park_home / "parked-ideas.json"

    def tearDown(self):
        self.tmpdir.cleanup()

    def clean_env(self, **extra):
        env = {k: v for k, v in os.environ.items() if k not in STORE_VARS}
        env["HOME"] = str(self.home)
        env.update(extra)
        return env

    def run_cmd(self, cmd, env):
        return subprocess.run(cmd, capture_output=True, text=True, env=env)

    def run_park(self, *args, env=None):
        if env is None:
            env = self.clean_env(AGT_PARK_HOME=str(self.park_home))
        return self.run_cmd([sys.executable, PARK, *args], env)

    def add_args(self, title="Home test"):
        return ["add", "--session", "feedface-0000-1111-2222-333344445555",
                "--title", title, "--summary", "Where the store lives.", "--keywords", "home"]

    def read_store(self):
        return json.loads(self.store.read_text())

    def add_sample(self, session="a1b2c3d4-1111-2222-3333-444455556666",
                   title="Lazy-load heavy joins", summary="Explored deferring joins.",
                   keywords="query-builder,performance", **extra):
        args = ["add", "--session", session, "--title", title,
                "--summary", summary, "--keywords", keywords]
        for k, v in extra.items():
            args += [f"--{k}", v]
        return self.run_park(*args)


class TestAdd(ParkTestCase):
    def test_add_creates_store_and_entry(self):
        result = self.add_sample()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.store.exists())
        data = self.read_store()
        self.assertEqual(data["config"]["staleDays"], 30)
        self.assertEqual(len(data["entries"]), 1)
        e = data["entries"][0]
        self.assertEqual(e["id"], "a1b2c3d4")
        self.assertEqual(e["sessionId"], "a1b2c3d4-1111-2222-3333-444455556666")
        self.assertEqual(e["title"], "Lazy-load heavy joins")
        self.assertEqual(e["keywords"], ["query-builder", "performance"])
        self.assertEqual(e["status"], "parked")
        self.assertIsNone(e["buriedAt"])
        self.assertTrue(e["parkedAt"].endswith("Z"))


class TestList(ParkTestCase):
    def test_list_json_separates_tiers(self):
        self.add_sample()
        result = self.run_park("list", "--json", "--all")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual(len(out["parked"]), 1)
        self.assertEqual(out["graveyard"], [])

    def test_list_flags_stale_entries(self):
        self.add_sample()
        # Backdate the entry well past the default 30-day threshold.
        data = self.read_store()
        data["entries"][0]["parkedAt"] = "2000-01-01T00:00:00Z"
        self.store.write_text(json.dumps(data))
        result = self.run_park("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("stale", result.stdout.lower())

    def test_list_stale_days_override_suppresses_flag(self):
        self.add_sample()
        data = self.read_store()
        data["entries"][0]["parkedAt"] = "2000-01-01T00:00:00Z"
        self.store.write_text(json.dumps(data))
        result = self.run_park("list", "--stale-days", "999999")
        self.assertNotIn("stale", result.stdout.lower())


class TestSearch(ParkTestCase):
    def test_search_matches_across_fields_json(self):
        self.add_sample(title="Lazy-load heavy joins", keywords="query-builder,performance")
        result = self.run_park("search", "performance", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        matches = json.loads(result.stdout)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["id"], "a1b2c3d4")

    def test_search_requires_all_terms(self):
        self.add_sample(summary="Explored deferring joins.")
        result = self.run_park("search", "performance", "nonexistentterm", "--json")
        self.assertEqual(json.loads(result.stdout), [])

    def test_search_excludes_graveyard_unless_all(self):
        self.add_sample()
        self.run_park("bury", "a1b2c3d4")
        without = self.run_park("search", "joins", "--json")
        self.assertEqual(json.loads(without.stdout), [])
        with_all = self.run_park("search", "joins", "--all", "--json")
        self.assertEqual(len(json.loads(with_all.stdout)), 1)


class TestShowBuryUnpark(ParkTestCase):
    def test_show_returns_entry_json(self):
        self.add_sample()
        result = self.run_park("show", "a1b2c3d4")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["title"], "Lazy-load heavy joins")

    def test_show_unknown_id_errors(self):
        self.add_sample()
        result = self.run_park("show", "deadbeef")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no parked idea", result.stderr.lower())

    def test_bury_then_unpark_round_trip(self):
        self.add_sample()
        bury = self.run_park("bury", "a1b2c3d4")
        self.assertEqual(bury.returncode, 0, bury.stderr)
        e = self.read_store()["entries"][0]
        self.assertEqual(e["status"], "buried")
        self.assertIsNotNone(e["buriedAt"])
        unpark = self.run_park("unpark", "a1b2c3d4")
        self.assertEqual(unpark.returncode, 0, unpark.stderr)
        e = self.read_store()["entries"][0]
        self.assertEqual(e["status"], "parked")
        self.assertIsNone(e["buriedAt"])


class TestConfig(ParkTestCase):
    def test_config_sets_persistent_stale_days(self):
        self.add_sample()
        result = self.run_park("config", "staleDays", "45")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_store()["config"]["staleDays"], 45)

    def test_config_rejects_unknown_key(self):
        self.add_sample()
        result = self.run_park("config", "bogusKey", "5")
        self.assertEqual(result.returncode, 1)
        self.assertIn("staledays", result.stderr.lower())


class TestReparkAndCollision(ParkTestCase):
    def test_repark_same_session_updates_not_duplicates(self):
        session = "a1b2c3d4-1111-2222-3333-444455556666"
        self.add_sample(session=session, title="First take")
        self.add_sample(session=session, title="Refined take", summary="Now with benchmarks.")
        data = self.read_store()
        self.assertEqual(len(data["entries"]), 1)
        self.assertEqual(data["entries"][0]["title"], "Refined take")
        self.assertEqual(data["entries"][0]["summary"], "Now with benchmarks.")

    def test_short_id_collision_extends_length(self):
        # Two different sessions sharing the first 8 chars.
        self.add_sample(session="a1b2c3d4-1111-2222-3333-444455556666", title="One")
        self.add_sample(session="a1b2c3d4-9999-8888-7777-666655554444", title="Two")
        ids = {e["id"] for e in self.read_store()["entries"]}
        self.assertEqual(len(ids), 2)
        self.assertIn("a1b2c3d4", ids)
        self.assertTrue(any(len(i) > 8 for i in ids))


class TestGracefulDegradation(ParkTestCase):
    def test_corrupt_store_fails_cleanly(self):
        self.park_home.mkdir()
        self.store.write_text("not json{")
        result = self.run_park("list")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unreadable", result.stderr.lower())
        self.assertNotIn("Traceback", result.stderr)

    def test_bad_timestamp_renders_unknown_age(self):
        self.add_sample()
        data = self.read_store()
        data["entries"][0]["parkedAt"] = "garbage"
        self.store.write_text(json.dumps(data))
        result = self.run_park("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("?", result.stdout)
        self.assertNotIn("Traceback", result.stdout)
        self.assertNotIn("Traceback", result.stderr)


class TestHomeLookup(ParkTestCase):
    """Where the store lives: PARK_STORE, then AGT_PARK_HOME, then the XDG default."""

    def test_agt_park_home_holds_the_store(self):
        result = self.run_park(*self.add_args())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_store()["entries"][0]["title"], "Home test")
        self.assertFalse((self.home / ".config").exists())

    def test_default_home_is_under_dot_config(self):
        env = self.clean_env()
        result = self.run_park(*self.add_args(), env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        store = self.home / ".config" / "agent-tools" / "park" / "parked-ideas.json"
        self.assertTrue(store.is_file())
        listed = self.run_park("list", "--json", env=env)
        self.assertEqual(json.loads(listed.stdout)["parked"][0]["title"], "Home test")

    def test_default_home_follows_xdg_config_home(self):
        xdg = self.tmp / "xdg"
        env = self.clean_env(XDG_CONFIG_HOME=str(xdg))
        result = self.run_park(*self.add_args(), env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((xdg / "agent-tools" / "park" / "parked-ideas.json").is_file())

    def test_park_store_overrides_the_home(self):
        override = self.tmp / "elsewhere" / "ideas.json"
        env = self.clean_env(AGT_PARK_HOME=str(self.park_home), PARK_STORE=str(override))
        result = self.run_park(*self.add_args(), env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(override.is_file())
        self.assertFalse(self.store.exists())

    def test_missing_home_reads_as_empty_and_names_the_path(self):
        result = self.run_park("list", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"parked": [], "graveyard": []})
        self.assertIn(str(self.store), result.stderr)
        self.assertIn("AGT_PARK_HOME", result.stderr)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1)
        self.assertFalse(self.park_home.exists(), "a read must not create the home")

    def test_first_add_is_quiet_and_creates_the_home(self):
        result = self.run_park(*self.add_args())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertTrue(self.store.is_file())

    def test_linked_home_reads_and_writes_the_target(self):
        # Setup's layout: the home is a link to a folder kept elsewhere.
        target = self.tmp / "kept-elsewhere"
        target.mkdir()
        self.park_home.symlink_to(target)
        self.assertEqual(self.run_park(*self.add_args()).returncode, 0)
        self.assertTrue((target / "parked-ideas.json").is_file())
        self.assertTrue(self.park_home.is_symlink())

    def test_linked_store_file_stays_linked(self):
        target = self.tmp / "kept-elsewhere" / "parked-ideas.json"
        target.parent.mkdir()
        self.park_home.mkdir()
        self.store.symlink_to(target)
        self.assertEqual(self.run_park(*self.add_args("First")).returncode, 0)
        self.assertEqual(self.run_park(*self.add_args("Second")).returncode, 0)
        self.assertTrue(self.store.is_symlink(), "save must not replace the link")
        self.assertEqual(json.loads(target.read_text())["entries"][0]["title"], "Second")

    def test_dangling_home_link_fails_in_one_line(self):
        # A home linked to a folder that is not there yet cannot hold the store.
        self.park_home.symlink_to(self.tmp / "not-there-yet")
        result = self.run_park(*self.add_args())
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn(str(self.park_home), result.stderr)
        self.assertIn("AGT_PARK_HOME", result.stderr)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1)


class TestDispatch(ParkTestCase):
    """`agt park` and the `park` shim reach the same CLI."""

    def test_agt_park_and_shim_via_symlink(self):
        env = self.clean_env(AGT_PARK_HOME=str(self.park_home))
        add = self.run_cmd([str(ROOT / "agt" / "agt"), "park", *self.add_args()], env)
        self.assertEqual(add.returncode, 0, add.stderr)
        self.assertIn("Parked feedface", add.stdout)
        bindir = self.tmp / "bin"
        bindir.mkdir()
        (bindir / "park").symlink_to(ROOT / "shims" / "park")
        listed = self.run_cmd([str(bindir / "park"), "list", "--json"], env)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertEqual(json.loads(listed.stdout)["parked"][0]["id"], "feedface")


if __name__ == "__main__":
    unittest.main()
