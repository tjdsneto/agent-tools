#!/usr/bin/env python3
"""Contract tests for the agt skills linker. Every case runs in a temporary HOME."""
import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.skills import skills  # noqa: E402

def make_world(tmp: Path, alpha_engines=("claude", "cursor")) -> dict:
    """A temp agent-tools root (manifest + skills/alpha) and a source holding beta and junk."""
    home, root, source = tmp / "home", tmp / "agent-tools", tmp / "source"
    home.mkdir(parents=True)
    (root / "skills/alpha").mkdir(parents=True)
    (root / "skills/alpha/SKILL.md").write_text("alpha\n")
    engines = ", ".join(f'"{e}"' for e in alpha_engines)
    # No engine binaries: detection must not depend on what is on this machine's PATH.
    (root / "manifest.toml").write_text(
        '[harness.claude]\nskill_root = "~/.claude/skills"\n'
        '[harness.cursor]\nskill_root = "~/.cursor/skills"\n'
        '[harness.hermes]\nskill_root = "~/.hermes/skills"\nuser_sources = false\n'
        f"[skill.alpha]\nengines = [{engines}]\n"
    )
    (source / "beta").mkdir(parents=True)
    (source / "beta/SKILL.md").write_text("beta\n")
    (source / ".git").mkdir()
    (source / ".git/SKILL.md").write_text("not a skill\n")
    (source / ".install-note.txt").write_text("junk\n")
    (source / "nofile").mkdir()
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(tmp / "config"), XDG_STATE_HOME=str(tmp / "state"))
    assert Path.home() == home, "the linker would see the real HOME"
    return {"home": home, "root": root, "source": source, "tmp": tmp,
            "config": tmp / "config/agent-tools/config.toml", "ledger": tmp / "state/agent-tools/skill-links.json"}


def write_config(w: dict, text: str) -> None:
    w["config"].parent.mkdir(parents=True, exist_ok=True)
    w["config"].write_text(text)


def default_config(w: dict, harnesses=("claude", "cursor"), extra="") -> None:
    names = ", ".join(f'"{h}"' for h in harnesses)
    write_config(w, f'harnesses = [{names}]\n{extra}[[skills.source]]\npath = "{w["source"]}"\n')


def run(w: dict, *argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = skills.main(list(argv) or ["install"], root=w["root"])
    return code, out.getvalue(), err.getvalue()


def kinds(stdout: str) -> list[str]:
    return [line.split()[0] for line in stdout.splitlines() if line and not line.startswith("wrote ")]


def ledger(w: dict) -> list[dict]:
    return json.loads(w["ledger"].read_text())["links"]


def snapshot(path: Path) -> dict:
    """Every entry under path (links not followed): type, link text or bytes."""
    found = {}
    for dirpath, dirnames, filenames in os.walk(path):
        for name in dirnames + filenames:
            entry = Path(dirpath) / name
            key = str(entry.relative_to(path))
            if entry.is_symlink():
                found[key] = ("link", os.readlink(entry))
            elif entry.is_file():
                found[key] = ("file", entry.read_bytes())
            else:
                found[key] = ("dir", None)
    return found


def test_fresh_install_links_dirs(w):
    default_config(w)
    code, out, err = run(w)
    assert code == 0, err
    home = w["home"]
    for harness in (".claude", ".cursor"):
        alpha, beta = home / harness / "skills/alpha", home / harness / "skills/beta"
        assert alpha.is_symlink() and os.readlink(alpha) == str(w["root"] / "skills/alpha")
        assert beta.is_symlink() and os.readlink(beta) == str(w["source"] / "beta")
        assert sorted(p.name for p in (home / harness / "skills").iterdir()) == ["alpha", "beta"]
    assert kinds(out) == ["create"] * 4, out
    entries = ledger(w)
    assert len(entries) == 4
    assert {(e["source"], tuple(e["harnesses"])) for e in entries} == {
        ("agent-tools", ("claude",)), ("agent-tools", ("cursor",)),
        (str(w["source"]), ("claude",)), (str(w["source"]), ("cursor",)),
    }


def test_second_run_is_all_noop(w):
    default_config(w)
    run(w)
    before = w["ledger"].read_bytes()
    code, out, _ = run(w)
    assert code == 0 and kinds(out) == ["noop"] * 4, out
    assert w["ledger"].read_bytes() == before


def test_real_skill_md_survives(w):
    default_config(w)
    own = w["home"] / ".claude/skills/beta/SKILL.md"
    own.parent.mkdir(parents=True)
    own.write_bytes(b"my own beta\n")
    code, out, _ = run(w)
    assert code == 0
    line = next(l for l in out.splitlines() if str(own.parent) + " " in l)
    assert line.startswith("skip"), line
    assert own.read_bytes() == b"my own beta\n" and not own.parent.is_symlink()
    assert str(own.parent) not in {e["dest"] for e in ledger(w)}


def test_foreign_symlink_survives(w):
    default_config(w)
    dest = w["home"] / ".claude/skills/beta"
    dest.parent.mkdir(parents=True)
    dest.symlink_to("/elsewhere")
    code, out, _ = run(w)
    assert code == 0
    assert next(l for l in out.splitlines() if str(dest) + " " in l).startswith("skip")
    assert os.readlink(dest) == "/elsewhere"
    assert str(dest) not in {e["dest"] for e in ledger(w)}
    run(w)
    assert os.readlink(dest) == "/elsewhere"


def test_removed_skill_is_cleaned_foreign_kept(w):
    default_config(w)
    run(w)
    gamma = w["home"] / ".claude/skills/gamma"
    gamma.symlink_to(w["tmp"])
    (w["source"] / "beta/SKILL.md").unlink()
    (w["source"] / "beta").rmdir()
    code, out, _ = run(w)
    assert code == 0
    assert sorted(kinds(out)) == ["noop", "noop", "remove", "remove"], out
    for harness in (".claude", ".cursor"):
        assert not os.path.lexists(w["home"] / harness / "skills/beta")
    assert len(ledger(w)) == 2
    assert gamma.is_symlink() and os.readlink(gamma) == str(w["tmp"])


def test_harness_disabled_and_root_moved(w):
    default_config(w)
    run(w)
    default_config(w, harnesses=("claude",))
    code, out, _ = run(w)
    assert code == 0 and sorted(kinds(out)) == ["noop", "noop", "remove", "remove"], out
    assert not os.path.lexists(w["home"] / ".cursor/skills/alpha")
    assert not os.path.lexists(w["home"] / ".cursor/skills/beta")
    default_config(w, harnesses=("claude",), extra='[harness.claude]\nskill_root = "~/new"\n')
    code, out, _ = run(w)
    assert code == 0 and sorted(kinds(out)) == ["create", "create", "remove", "remove"], out
    assert not os.path.lexists(w["home"] / ".claude/skills/alpha")
    assert os.readlink(w["home"] / "new/alpha") == str(w["root"] / "skills/alpha")
    assert os.readlink(w["home"] / "new/beta") == str(w["source"] / "beta")
    assert {e["dest"] for e in ledger(w)} == {str(w["home"] / "new/alpha"), str(w["home"] / "new/beta")}


def test_hermes_needs_explicit_engines(w):
    hermes = w["home"] / ".hermes/skills"
    hermes.mkdir(parents=True)
    default_config(w, harnesses=("claude", "hermes"))
    run(w)
    assert list(hermes.iterdir()) == []
    assert (w["home"] / ".claude/skills/beta").is_symlink()
    write_config(w, f'harnesses = ["claude", "hermes"]\n[[skills.source]]\npath = "{w["source"]}"\n'
                    'engines = ["hermes"]\n')
    run(w)
    assert os.readlink(hermes / "beta") == str(w["source"] / "beta")
    assert not os.path.lexists(w["home"] / ".claude/skills/beta")


def test_hermes_agent_tools_skill_by_engines(w):
    w = make_world(w["tmp"] / "hermes-engines", alpha_engines=("hermes",))
    hermes = w["home"] / ".hermes/skills"
    hermes.mkdir(parents=True)
    default_config(w, harnesses=("claude", "hermes"))
    run(w)
    assert os.readlink(hermes / "alpha") == str(w["root"] / "skills/alpha")
    assert not os.path.lexists(w["home"] / ".claude/skills/alpha")


def test_hermes_root_missing_gets_nothing(w):
    w = make_world(w["tmp"] / "hermes-missing", alpha_engines=("hermes",))
    default_config(w, harnesses=("hermes",))
    code, out, _ = run(w)
    assert code == 0 and kinds(out) == [], out
    assert not os.path.lexists(w["home"] / ".hermes")


def test_collision_first_wins(w):
    default_config(w)
    (w["source"] / "alpha").mkdir()
    (w["source"] / "alpha/SKILL.md").write_text("source alpha\n")
    code, out, err = run(w)
    assert code == 0
    assert str(w["root"] / "skills/alpha") in err and str(w["source"] / "alpha") in err, err
    assert os.readlink(w["home"] / ".claude/skills/alpha") == str(w["root"] / "skills/alpha")


def test_no_write_through_symlinked_dir(w):
    default_config(w)
    other = w["tmp"] / "other/alpha"
    other.mkdir(parents=True)
    (other / "SKILL.md").write_bytes(b"foreign alpha\n")
    dest = w["home"] / ".claude/skills/alpha"
    dest.parent.mkdir(parents=True)
    dest.symlink_to(other)
    before = snapshot(w["tmp"] / "other")
    code, out, _ = run(w)
    assert code == 0
    assert next(l for l in out.splitlines() if str(dest) + " " in l).startswith("skip")
    assert snapshot(w["tmp"] / "other") == before
    assert os.readlink(dest) == str(other)
    assert str(dest) not in {e["dest"] for e in ledger(w)}


def test_shared_root_two_harnesses(w):
    default_config(w, extra='[harness.claude]\nskill_root = "~/shared"\n'
                             '[harness.cursor]\nskill_root = "~/shared"\n')
    code, out, _ = run(w)
    assert code == 0 and kinds(out) == ["create", "create"], out
    entries = ledger(w)
    assert len(entries) == 2 and all(e["harnesses"] == ["claude", "cursor"] for e in entries), entries
    default_config(w, harnesses=("claude",), extra='[harness.claude]\nskill_root = "~/shared"\n'
                                                   '[harness.cursor]\nskill_root = "~/shared"\n')
    code, out, _ = run(w)
    assert code == 0 and kinds(out) == ["noop", "noop"], out
    assert (w["home"] / "shared/alpha").is_symlink() and (w["home"] / "shared/beta").is_symlink()
    assert all(e["harnesses"] == ["claude"] for e in ledger(w))


def test_dry_run_changes_nothing(w):
    (w["home"] / ".claude").mkdir()
    before = snapshot(w["tmp"])
    code, out, _ = run(w, "install", "--dry-run")
    assert code == 0
    assert kinds(out) == ["create"], out
    assert "alpha" in out and "wrote " not in out
    assert snapshot(w["tmp"]) == before
    assert not w["config"].exists() and not w["ledger"].exists()
    default_config(w)
    run(w)
    (w["source"] / "beta/SKILL.md").unlink()
    (w["source"] / "beta").rmdir()
    before = snapshot(w["tmp"])
    code, out, _ = run(w, "install", "--dry-run")
    assert code == 0 and sorted(kinds(out)) == ["noop", "noop", "remove", "remove"], out
    assert snapshot(w["tmp"]) == before


def test_install_writes_starter_once(w):
    (w["home"] / ".claude").mkdir()
    code, out, _ = run(w)
    assert code == 0
    assert f"wrote {w['config']} with harnesses: claude" in out, out
    assert w["config"].read_text() == 'harnesses = ["claude"]\n'
    assert (w["home"] / ".claude/skills/alpha").is_symlink()
    assert not os.path.lexists(w["home"] / ".cursor")
    before = w["config"].read_bytes()
    (w["home"] / ".cursor").mkdir()
    code, out, _ = run(w)
    assert code == 0 and "wrote " not in out
    assert w["config"].read_bytes() == before


def test_missing_source_warns(w):
    missing = w["tmp"] / "not-cloned"
    write_config(w, f'harnesses = ["claude"]\n[[skills.source]]\npath = "{missing}"\n'
                    f'[[skills.source]]\npath = "{w["source"]}"\n')
    code, out, err = run(w)
    assert code == 0
    assert str(missing) in err and "warning:" in err, err
    assert (w["home"] / ".claude/skills/alpha").is_symlink()
    assert (w["home"] / ".claude/skills/beta").is_symlink()


def test_owned_link_changed_by_someone_else_is_kept(w):
    default_config(w)
    run(w)
    dest = w["home"] / ".claude/skills/beta"
    dest.unlink()
    dest.symlink_to("/someone/else")
    code, out, _ = run(w)
    assert code == 0
    assert next(l for l in out.splitlines() if str(dest) + " " in l).startswith("skip")
    assert os.readlink(dest) == "/someone/else"
    assert str(dest) not in {e["dest"] for e in ledger(w)}


def test_unwanted_owned_dest_replaced_is_not_removed(w):
    default_config(w)
    run(w)
    (w["source"] / "beta/SKILL.md").unlink()
    (w["source"] / "beta").rmdir()
    claude, cursor = w["home"] / ".claude/skills/beta", w["home"] / ".cursor/skills/beta"
    claude.unlink()
    claude.symlink_to("/someone/else")
    cursor.unlink()
    cursor.mkdir()
    (cursor / "SKILL.md").write_bytes(b"real beta\n")
    code, out, _ = run(w)
    assert code == 0
    for dest in (claude, cursor):
        line = next(l for l in out.splitlines() if str(dest) + " " in l)
        assert line.startswith("skip") and "dropped from the ledger" in line, line
    assert os.readlink(claude) == "/someone/else"
    assert (cursor / "SKILL.md").read_bytes() == b"real beta\n"
    assert {e["dest"] for e in ledger(w)} == {
        str(w["home"] / ".claude/skills/alpha"), str(w["home"] / ".cursor/skills/alpha"),
    }


def test_owned_link_retargets_when_source_moves(w):
    default_config(w)
    run(w)
    moved = w["tmp"] / "moved"
    w["source"].rename(moved)
    write_config(w, f'harnesses = ["claude", "cursor"]\n[[skills.source]]\npath = "{moved}"\n')
    code, out, _ = run(w)
    assert code == 0 and sorted(kinds(out)) == ["noop", "noop", "retarget", "retarget"], out
    assert os.readlink(w["home"] / ".claude/skills/beta") == str(moved / "beta")
    assert not list((w["home"] / ".claude/skills").glob(".*"))


def test_status_and_usage(w):
    default_config(w)
    run(w)
    code, out, _ = run(w, "status")
    assert code == 0 and kinds(out) == ["noop"] * 4
    assert "source: agent-tools; harnesses: claude" in out, out
    assert run(w, "bogus")[0] == 2
    assert run(w, "status", "--dry-run")[0] == 2


def test_bad_config_stops_before_linking(w):
    write_config(w, 'harnesses = ["claude", "nope"]\n')
    code, _, err = run(w)
    assert code == 1 and "nope" in err, err
    assert not os.path.lexists(w["home"] / ".claude")


def test_failed_action_exits_nonzero_and_keeps_ledger(w):
    default_config(w, harnesses=("claude", "cursor"))
    (w["home"] / ".cursor").mkdir()
    (w["home"] / ".cursor/skills").write_text("a file where the skill root should be\n")
    code, _, err = run(w)
    assert code == 1, (code, err)
    assert "create" in err and ".cursor/skills" in err, err
    # The links that could be made are still made and recorded.
    assert {e["dest"] for e in ledger(w)} == {
        str(w["home"] / ".claude/skills/alpha"), str(w["home"] / ".claude/skills/beta"),
    }


def test_failed_retarget_keeps_ownership(w):
    default_config(w, harnesses=("claude",))
    run(w)
    moved = w["tmp"] / "moved"
    w["source"].rename(moved)
    write_config(w, f'harnesses = ["claude"]\n[[skills.source]]\npath = "{moved}"\n')
    skill_root = w["home"] / ".claude/skills"
    skill_root.chmod(0o555)  # the retarget's temp link cannot be made
    try:
        code, _, err = run(w)
    finally:
        skill_root.chmod(0o755)
    assert code == 1 and "retarget" in err, err
    beta = next(e for e in ledger(w) if e["dest"] == str(skill_root / "beta"))
    assert beta["target"] == str(w["source"] / "beta"), beta
    # Next run, with the folder writable again, retargets it.
    code, out, _ = run(w)
    assert code == 0 and os.readlink(skill_root / "beta") == str(moved / "beta"), out


def test_ledger_entry_without_dest_is_a_ledger_error(w):
    default_config(w)
    w["ledger"].parent.mkdir(parents=True)
    w["ledger"].write_text('{"links": [{"target": "/x"}]}\n')
    code, _, err = run(w)
    assert code == 1 and str(w["ledger"]) in err and "Traceback" not in err, err
    assert not os.path.lexists(w["home"] / ".claude")


def test_source_that_is_a_file_says_so(w):
    not_a_folder = w["tmp"] / "a-file"
    not_a_folder.write_text("x\n")
    write_config(w, f'harnesses = ["claude"]\n[[skills.source]]\npath = "{not_a_folder}"\n')
    code, _, err = run(w)
    assert code == 0 and "is not a folder" in err and "does not exist" not in err, err


if __name__ == "__main__":
    failed = 0
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            with tempfile.TemporaryDirectory() as tmp:
                world = make_world(Path(tmp).resolve())
                try:
                    test(world)
                except Exception as exc:  # report every failing case, not only the first
                    failed += 1
                    print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    if failed:
        sys.exit(1)
    print("OK test_skills_linker")
