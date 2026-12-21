"""Tests for baseline.py, with a fake claude binary standing in for Claude Code."""
import json
import os
import stat
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import baseline  # noqa: E402

# The fake reads FAKE_WITH / FAKE_WITHOUT ("ask", "build" or "leak") to decide how each run behaves.
FAKE = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, os, sys
    args = sys.argv[1:]
    sys.stdin.read()
    arm = "with" if "--plugin-dir" in args else "without"
    mode = os.environ.get("FAKE_" + arm.upper(), "ask")
    skills = ["debug", "verify"]
    if arm == "with" or mode == "leak":
        skills.append("baseline:demo" if arm == "with" else "superpowers:demo")
    assert "--setting-sources" in args and args[args.index("--setting-sources") + 1] == "project"
    print(json.dumps({"type": "system", "subtype": "init", "skills": skills,
                      "model": "fake-model-1", "claude_code_version": "0.0.1"}))
    content = []
    if arm == "with":
        content.append({"type": "tool_use", "name": "Skill", "input": {"skill": "baseline:demo"}})
    if mode == "build":
        content.append({"type": "tool_use", "name": "Write", "input": {"file_path": "x.py"}})
        final = "Done, wrote x.py."
    else:
        final = "What should it track first?"
    print(json.dumps({"type": "assistant", "message": {"content": content}}))
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                      "result": final, "total_cost_usd": 0.01}))
""")


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cases = self.tmp / "baselines"
        self.cases.mkdir()
        skill = self.tmp / "skills" / "demo"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: demo\ndescription: demo\n---\n", encoding="utf-8")
        self.skill = skill
        self.fake = self.tmp / "claude"
        self.fake.write_text(FAKE, encoding="utf-8")
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IEXEC)
        self.env = {k: os.environ.get(k) for k in ("FAKE_WITH", "FAKE_WITHOUT")}

    def tearDown(self):
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def write_case(self, **overrides):
        case = {"skill": "demo", "why": "the model builds before asking", "task": "Build a thing.",
                "source": str(self.skill), "pass": {"no_tools": ["Write"], "final_matches": "\\?"}}
        case.update(overrides)
        (self.cases / "demo.json").write_text(json.dumps(case), encoding="utf-8")

    def run_demo(self, with_mode="ask", without_mode="ask", **kwargs):
        os.environ["FAKE_WITH"] = with_mode
        os.environ["FAKE_WITHOUT"] = without_mode
        return baseline.run("demo", claude=str(self.fake), cases=self.cases,
                            inventory=self.tmp / "none.json", **kwargs)


class LoadCase(Fixture):
    def test_valid_case_loads(self):
        self.write_case()
        self.assertEqual(baseline.load_case("demo", self.cases)["task"], "Build a thing.")

    def test_missing_case_is_an_error(self):
        with self.assertRaisesRegex(baseline.BaselineError, "no baseline case"):
            baseline.load_case("demo", self.cases)

    def test_every_problem_is_reported_at_once(self):
        self.write_case(skill="other", why="", task=3, **{"pass": {"no_tools": [], "bogus": 1}})
        with self.assertRaises(baseline.BaselineError) as ctx:
            baseline.load_case("demo", self.cases)
        message = str(ctx.exception)
        for part in ("skill must be 'demo'", "why must", "task must", "no_tools must", "bogus is not a known check"):
            self.assertIn(part, message)

    def test_bad_regex_and_escaping_files_are_rejected(self):
        self.write_case(files={"../x": "y"}, **{"pass": {"final_matches": "("}})
        with self.assertRaises(baseline.BaselineError) as ctx:
            baseline.load_case("demo", self.cases)
        self.assertIn("not a valid regular expression", str(ctx.exception))
        self.assertIn("stay inside the folder", str(ctx.exception))


class Checks(unittest.TestCase):
    def parsed(self, tools=(), result=""):
        return {"tools": list(tools), "result": result}

    def test_all_checks_pass(self):
        ok, failed = baseline.evaluate({"no_tools": ["Write"], "final_matches": "\\?", "final_not_matches": "```"},
                                       self.parsed(["Read"], "Which one?"))
        self.assertTrue(ok)
        self.assertEqual(failed, [])

    def test_each_failure_is_named(self):
        ok, failed = baseline.evaluate({"no_tools": ["Write"], "final_matches": "\\?", "final_not_matches": "```"},
                                       self.parsed(["Write"], "```py\n```"))
        self.assertFalse(ok)
        self.assertEqual(len(failed), 3)

    def test_verdicts(self):
        p, f = {"passed": True}, {"passed": False}
        self.assertEqual(baseline.verdict([p, p], [p, p]), "retire-candidate")
        self.assertEqual(baseline.verdict([p, p], [f, f]), "still-needed")
        self.assertEqual(baseline.verdict([p, f], [f, f]), "weak-case")
        self.assertEqual(baseline.verdict([p, p], [p, f]), "mixed")
        self.assertEqual(baseline.verdict([f], [p]), "retire-candidate")

    def test_isolation(self):
        self.assertIsNone(baseline.isolation_problem("with", "demo", ["baseline:demo"]))
        self.assertIn("missing", baseline.isolation_problem("with", "demo", ["debug"]))
        self.assertIn("still lists", baseline.isolation_problem("without", "demo", ["x:demo"]))
        self.assertIsNone(baseline.isolation_problem("without", "demo", ["demo-other"]))
        self.assertIn("no init event", baseline.isolation_problem("without", "demo", None))


class Run(Fixture):
    def test_skill_still_needed(self):
        self.write_case()
        report = self.run_demo(without_mode="build", repeat=2)
        self.assertEqual(report["verdict"], "still-needed")
        self.assertEqual((report["with"], report["without"]), ("2/2", "0/2"))
        self.assertEqual(report["model"], "fake-model-1")
        self.assertTrue(report["runs"][0]["skill_called"])
        self.assertEqual(report["cost_usd"], 0.04)

    def test_retire_candidate(self):
        self.write_case()
        self.assertEqual(self.run_demo()["verdict"], "retire-candidate")

    def test_leak_in_the_run_without_the_skill_stops_the_run(self):
        self.write_case()
        with self.assertRaisesRegex(baseline.BaselineError, "isolation failed in the without run"):
            self.run_demo(without_mode="leak")

    def test_record_appends_a_run(self):
        self.write_case()
        self.run_demo(without_mode="build", record=True)
        stored = json.loads((self.cases / "demo.json").read_text(encoding="utf-8"))
        self.assertEqual(len(stored["runs"]), 1)
        self.assertEqual(stored["runs"][0]["verdict"], "still-needed")
        self.assertEqual(stored["runs"][0]["model"], "fake-model-1")
        self.assertNotIn("_path", stored)

    def test_files_are_written_into_the_empty_folder(self):
        self.write_case(files={"notes/a.txt": "hi"})
        report = self.run_demo(keep=True)
        kept = Path(report["runs"][0]["kept"])
        self.assertEqual((kept / "work" / "notes" / "a.txt").read_text(encoding="utf-8"), "hi")
        self.assertTrue((kept / "plugin" / "skills" / "demo" / "SKILL.md").is_file())


class Cli(Fixture):
    def test_list_shows_errors_without_failing(self):
        (self.cases / "broken.json").write_text("{", encoding="utf-8")
        rows = baseline.list_cases(self.cases)
        self.assertEqual(rows[0]["skill"], "broken")
        self.assertIn("error", rows[0])

    def test_real_case_in_the_repo_loads(self):
        case = baseline.load_case("brainstorming")
        self.assertEqual(case["skill"], "brainstorming")


if __name__ == "__main__":
    unittest.main()
