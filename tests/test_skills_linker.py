#!/usr/bin/env python3
"""Contract tests for the agt skills linker. Every case runs in a temporary HOME."""
import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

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
        '[harness.cursor]\nskill_root = "~/.cursor/skills"\nlegacy_skill_roots = ["~/.cursor/skills-cursor"]\n'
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
    assert sorted(kinds(out)) == ["noop", "noop", "remove", "remove", "skip"], out
    assert next(l for l in out.splitlines() if str(gamma) + " " in l).startswith("skip")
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


def per_file_dir(dest: Path, skill: Path, names=("SKILL.md", "references")) -> None:
    """The old linkers' shape: a real folder holding one link per file of the skill."""
    dest.mkdir(parents=True)
    for name in names:
        (dest / name).symlink_to(skill / name)


def line_for(out: str, dest: Path) -> str:
    return next(l for l in out.splitlines() if str(dest) + " " in l)


def test_per_file_dir_migrates(w):
    default_config(w)
    alpha = w["root"] / "skills/alpha"
    (alpha / "references").mkdir()
    (alpha / "references/a.md").write_text("ref\n")
    dest = w["home"] / ".claude/skills/alpha"
    per_file_dir(dest, alpha)
    code, out, err = run(w, "install", "--dry-run")
    assert code == 0 and line_for(out, dest).startswith("migrate"), out
    assert not dest.is_symlink() and (dest / "SKILL.md").is_symlink()
    code, out, err = run(w)
    assert code == 0, err
    assert line_for(out, dest).startswith("migrate"), out
    assert dest.is_symlink() and os.readlink(dest) == str(alpha)
    assert (alpha / "SKILL.md").read_text() == "alpha\n" and (alpha / "references/a.md").is_file()
    assert str(dest) in {e["dest"] for e in ledger(w)}
    code, out, _ = run(w)
    assert code == 0 and line_for(out, dest).startswith("noop"), out


def test_per_file_dir_not_wanted_is_removed(w):
    default_config(w, harnesses=("claude",))
    old = w["home"] / ".claude/skills/beta"
    per_file_dir(old, w["source"] / "beta", names=("SKILL.md",))
    # Same skill, linked per file by an old linker into a folder the new layout does not use.
    (w["source"] / "beta").rename(w["source"] / "gone")
    code, out, err = run(w)
    assert code == 0, err
    assert line_for(out, old).startswith("remove"), out
    assert not os.path.lexists(old)
    assert (w["source"] / "gone/SKILL.md").read_text() == "beta\n"


def test_mixed_dir_skipped(w):
    default_config(w)
    alpha = w["root"] / "skills/alpha"
    dest = w["home"] / ".claude/skills/alpha"
    per_file_dir(dest, alpha, names=("SKILL.md",))
    (dest / "notes.md").write_bytes(b"mine\n")
    before = snapshot(dest)
    code, out, _ = run(w)
    assert code == 0 and line_for(out, dest).startswith("skip"), out
    assert snapshot(dest) == before and not dest.is_symlink()
    assert str(dest) not in {e["dest"] for e in ledger(w)}


def test_empty_dir_is_not_a_per_file_install(w):
    default_config(w)
    dest = w["home"] / ".claude/skills/alpha"
    dest.mkdir(parents=True)
    code, out, _ = run(w)
    assert code == 0 and line_for(out, dest).startswith("skip"), out
    assert dest.is_dir() and not dest.is_symlink()


def test_legacy_cursor_root_moves(w):
    default_config(w)
    legacy = w["home"] / ".cursor/skills-cursor"
    legacy.mkdir(parents=True)
    (legacy / "beta").symlink_to(w["source"] / "beta")
    per_file_dir(legacy / "alpha", w["root"] / "skills/alpha", names=("SKILL.md",))
    (legacy / "create-rule").mkdir()
    (legacy / "create-rule/SKILL.md").write_bytes(b"cursor's own\n")
    (legacy / ".cursor-managed-skills-manifest.json").write_bytes(b"{}\n")
    cursors_own = {k: v for k, v in snapshot(legacy).items() if not k.startswith(("alpha", "beta"))}
    code, out, err = run(w, "install", "--dry-run")
    assert code == 0, err
    assert line_for(out, legacy / "beta").startswith("remove"), out
    assert line_for(out, legacy / "alpha").startswith("remove"), out
    assert "create-rule" not in out and "cursor-managed" not in out, out
    code, out, err = run(w)
    assert code == 0, err
    assert not os.path.lexists(legacy / "beta") and not os.path.lexists(legacy / "alpha")
    assert os.readlink(w["home"] / ".cursor/skills/beta") == str(w["source"] / "beta")
    assert os.readlink(w["home"] / ".cursor/skills/alpha") == str(w["root"] / "skills/alpha")
    assert snapshot(legacy) == cursors_own
    assert not any(e["dest"].startswith(str(legacy)) for e in ledger(w)), ledger(w)
    code, out, _ = run(w)
    assert code == 0 and kinds(out) == ["noop"] * 4, out


def assert_symlinked_root_is_skipped(w, root, harness):
    default_config(w, harnesses=(harness,))
    outside = w["tmp"] / "outside"
    outside.mkdir()
    (outside / "retired").symlink_to(w["source"] / "beta")
    (outside / "notes").write_bytes(b"leave this alone")
    root.parent.mkdir(parents=True)
    root.symlink_to(outside, target_is_directory=True)
    before = snapshot(outside)

    code, out, err = run(w, "install", "--dry-run")
    assert code == 0, err
    assert line_for(out, root).startswith("skip"), out
    assert snapshot(outside) == before
    code, out, err = run(w)
    assert code == 1 and "symlink" in out, (code, out, err)
    assert root.is_symlink() and snapshot(outside) == before


def test_symlinked_current_root_is_skipped(w):
    assert_symlinked_root_is_skipped(w, w["home"] / ".claude/skills", "claude")


def test_symlinked_legacy_root_is_skipped(w):
    assert_symlinked_root_is_skipped(w, w["home"] / ".cursor/skills-cursor", "cursor")


def legacy_beta(w, target=None):
    old = w["home"] / ".cursor/skills-cursor/beta"
    old.parent.mkdir(parents=True)
    old.symlink_to(target or w["source"] / "beta")
    return old, w["home"] / ".cursor/skills/beta"


def test_legacy_link_survives_blocked_destination(w):
    default_config(w, harnesses=("cursor",))
    old, dest = legacy_beta(w)
    dest.parent.mkdir(parents=True)
    before = snapshot(old.parent)
    for shape in ("file", "directory", "foreign link"):
        if shape == "file":
            dest.write_bytes(b"real file")
        elif shape == "directory":
            dest.mkdir()
        else:
            dest.symlink_to(w["tmp"] / "foreign")
        code, out, err = run(w, "install", "--dry-run")
        assert code == 0, err
        assert line_for(out, old).startswith("skip"), out
        code, out, err = run(w)
        assert code == 1 and line_for(out, dest).startswith("skip"), (code, out, err)
        assert snapshot(old.parent) == before
        if shape == "directory":
            dest.rmdir()
        else:
            dest.unlink()
    assert run(w)[0] == 0
    assert not old.is_symlink() and (dest / "SKILL.md").is_file()


def test_legacy_link_survives_failed_create(w):
    default_config(w, harnesses=("cursor",))
    old, dest = legacy_beta(w)
    symlink = os.symlink

    def fail_create(target, path):
        if path == dest:
            raise OSError("injected create failure")
        symlink(target, path)

    with patch.object(skills.os, "symlink", side_effect=fail_create):
        code, _, err = run(w)
    assert code == 1 and "injected create failure" in err, (code, err)
    assert old.is_symlink() and not os.path.lexists(dest)
    assert (old / "SKILL.md").is_file()
    assert run(w)[0] == 0 and not old.is_symlink()


def test_legacy_dangling_link_moves_when_replacement_is_usable(w):
    default_config(w, harnesses=("cursor",))
    old, dest = legacy_beta(w, target=w["source"] / "retired")
    assert old.is_symlink() and not old.exists()
    code, out, err = run(w)
    assert code == 0 and line_for(out, old).startswith("remove"), (code, out, err)
    assert not old.is_symlink() and (dest / "SKILL.md").is_file()


def test_legacy_link_into_another_harness_is_preserved(w):
    default_config(w)
    claude = w["home"] / ".claude/skills/beta"
    claude.parent.mkdir(parents=True)
    claude.symlink_to(w["source"] / "beta")
    old, dest = legacy_beta(w, target=claude)
    code, out, err = run(w)
    assert code == 0 and line_for(out, old).startswith("skip"), (code, out, err)
    assert os.readlink(old) == str(claude) and (dest / "SKILL.md").is_file()


def test_legacy_link_survives_replacement_that_points_back_to_it(w):
    default_config(w, harnesses=("cursor",))
    old, dest = legacy_beta(w)
    dest.parent.mkdir(parents=True)
    dest.symlink_to(old)
    code, out, err = run(w)
    assert code == 1 and "replacement" in err, (code, out, err)
    assert (old / "SKILL.md").is_file() and (dest / "SKILL.md").is_file()


def test_legacy_link_survives_replacement_with_indirect_source_dependency(w):
    default_config(w, harnesses=("cursor",))
    original = w["source"] / "original"
    (w["source"] / "beta").rename(original)
    old, dest = legacy_beta(w, target=original)
    (w["source"] / "beta").mkdir()
    (w["source"] / "beta/SKILL.md").symlink_to(old / "SKILL.md")

    code, out, err = run(w)
    assert code == 1 and "replacement" in err, (code, out, err)
    assert (old / "SKILL.md").is_file() and (dest / "SKILL.md").is_file()


def loop_world(w):
    """Cursor's alpha links a declared source's alpha; agent-tools' alpha, which wins the name,
    reads its SKILL.md through that same link, so pointing the link at it would loop."""
    default_config(w, harnesses=("cursor",))
    source_alpha = w["source"] / "alpha"
    source_alpha.mkdir()
    (source_alpha / "SKILL.md").write_text("source alpha\n")
    dest = w["home"] / ".cursor/skills/alpha"
    dest.parent.mkdir(parents=True)
    dest.symlink_to(source_alpha)
    skill_md = w["root"] / "skills/alpha/SKILL.md"
    skill_md.unlink()
    skill_md.symlink_to(dest / "SKILL.md")
    assert skill_md.is_file()
    return dest, source_alpha


def assert_loop_refused(w, dest, source_alpha):
    code, out, err = run(w, "install", "--dry-run")
    assert code == 0 and line_for(out, dest).startswith("skip"), out
    code, out, err = run(w)
    assert code == 1 and line_for(out, dest).startswith("skip"), (code, out, err)
    assert os.readlink(dest) == str(source_alpha) and (dest / "SKILL.md").is_file()


def test_adopted_link_is_not_retargeted_into_a_loop(w):
    dest, source_alpha = loop_world(w)
    assert_loop_refused(w, dest, source_alpha)
    assert str(dest) not in {e["dest"] for e in ledger(w)}


def test_owned_link_is_not_retargeted_into_a_loop(w):
    dest, source_alpha = loop_world(w)
    entry = {"dest": str(dest), "target": str(source_alpha), "source": str(w["source"]), "harnesses": ["cursor"]}
    skills.save_ledger(w["ledger"], {"version": 1, "links": [entry]})
    assert_loop_refused(w, dest, source_alpha)
    assert entry in ledger(w)


def chain_world(w):
    """beta is for Cursor only. The old Cursor link reads through an old Claude link, which is
    no longer wanted; the Cursor one points into another harness, so it is not this tool's."""
    write_config(w, f'harnesses = ["claude", "cursor"]\n[[skills.source]]\npath = "{w["source"]}"\n'
                    'engines = ["cursor"]\n')
    claude = w["home"] / ".claude/skills/beta"
    claude.parent.mkdir(parents=True)
    claude.symlink_to(w["source"] / "beta")
    old, dest = legacy_beta(w, target=claude)
    return claude, old, dest


def test_blocked_move_keeps_the_link_the_old_install_reads_through(w):
    claude, old, dest = chain_world(w)
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b"real file")
    code, out, err = run(w)
    assert code == 1 and line_for(out, claude).startswith("skip"), (code, out, err)
    assert str(old) in line_for(out, claude), out
    assert os.readlink(claude) == str(w["source"] / "beta") and (old / "SKILL.md").is_file()


def test_unwanted_link_waits_for_the_foreign_link_that_reads_through_it(w):
    claude, old, dest = chain_world(w)
    code, out, err = run(w)
    assert code == 1 and line_for(out, claude).startswith("skip"), (code, out, err)
    assert (dest / "SKILL.md").is_file() and (old / "SKILL.md").is_file()
    old.unlink()  # the user clears the foreign link
    code, out, err = run(w)
    assert code == 0 and not os.path.lexists(claude), (code, out, err)


def test_new_link_keeps_the_old_link_it_reads_through(w):
    write_config(w, f'harnesses = ["claude", "cursor"]\n[[skills.source]]\npath = "{w["source"]}"\n'
                    'engines = ["cursor"]\n')
    claude_beta = w["home"] / ".claude/skills/beta"
    claude_beta.parent.mkdir(parents=True)
    claude_beta.symlink_to(w["source"] / "beta")
    skill_md = w["root"] / "skills/alpha/SKILL.md"
    skill_md.unlink()
    skill_md.symlink_to(claude_beta / "SKILL.md")
    code, out, err = run(w)
    assert code == 1 and line_for(out, claude_beta).startswith("skip"), (code, out, err)
    for harness in (".claude", ".cursor"):
        assert (w["home"] / harness / "skills/alpha/SKILL.md").is_file()


def test_legacy_link_kept_while_a_foreign_link_reads_through_it(w):
    default_config(w)
    old, dest = legacy_beta(w)
    gamma = w["home"] / ".claude/skills/gamma"
    gamma.parent.mkdir(parents=True)
    gamma.symlink_to(old)
    code, out, err = run(w)
    assert code == 1 and line_for(out, old).startswith("skip"), (code, out, err)
    assert str(gamma) in line_for(out, old), out
    assert (gamma / "SKILL.md").is_file() and (dest / "SKILL.md").is_file()


def test_legacy_move_to_shared_root(w):
    default_config(w, extra='[harness.claude]\nskill_root = "~/.cursor/skills"\n')
    old, dest = legacy_beta(w)
    code, out, err = run(w)
    assert code == 0, err
    assert line_for(out, old).startswith("remove"), out
    assert not old.is_symlink() and (dest / "SKILL.md").is_file()
    assert [e["harnesses"] for e in ledger(w) if e["dest"] == str(dest)] == [["claude", "cursor"]]


def test_per_file_folder_survives_failed_replacement(w):
    default_config(w, harnesses=("claude",))
    dest = w["home"] / ".claude/skills/alpha"
    per_file_dir(dest, w["root"] / "skills/alpha", names=("SKILL.md",))
    before = snapshot(dest.parent)
    with patch.object(skills.os, "symlink", side_effect=OSError("injected create failure")):
        code, _, err = run(w)
    assert code == 1 and "injected create failure" in err, (code, err)
    assert snapshot(dest.parent) == before


def test_per_file_folder_is_restored_if_swap_fails(w):
    write_config(w, 'harnesses = ["claude"]\n')
    dest = w["home"] / ".claude/skills/alpha"
    per_file_dir(dest, w["root"] / "skills/alpha", names=("SKILL.md",))
    before = snapshot(dest.parent)
    replace = os.replace

    def fail_swap(source, target):
        if target == dest:
            raise OSError("injected swap failure")
        replace(source, target)

    with patch.object(skills.os, "replace", side_effect=fail_swap):
        code, _, err = run(w)
    assert code == 1 and "injected swap failure" in err, (code, err)
    assert snapshot(dest.parent) == before


def test_owned_link_under_symlinked_root_keeps_ledger_entry(w):
    default_config(w, harnesses=("claude",))
    assert run(w)[0] == 0
    before_ledger = ledger(w)
    root = w["home"] / ".claude/skills"
    outside = w["tmp"] / "outside"
    root.rename(outside)
    root.symlink_to(outside)
    before = snapshot(outside)

    default_config(w, harnesses=())
    code, out, err = run(w)
    assert code == 1 and "symlinked" in out, (code, out, err)
    assert snapshot(outside) == before and ledger(w) == before_ledger


def test_apply_rechecks_root_after_planning(w):
    default_config(w, harnesses=("cursor",))
    old, dest = legacy_beta(w)
    dest.parent.mkdir(parents=True)
    symlink = os.symlink
    outside = w["tmp"] / "outside"

    def swap_legacy_root(target, path):
        symlink(target, path)
        if path == dest:
            old.parent.rename(outside)
            symlink(outside, old.parent)

    with patch.object(skills.os, "symlink", side_effect=swap_legacy_root):
        code, _, err = run(w)
    assert code == 1 and "symlinked directory" in err, (code, err)
    assert (old / "SKILL.md").is_file() and (outside / "beta").is_symlink()
    assert (dest / "SKILL.md").is_file()


def test_legacy_root_of_disabled_harness_untouched(w):
    default_config(w, harnesses=("claude",))
    legacy = w["home"] / ".cursor/skills-cursor"
    legacy.mkdir(parents=True)
    (legacy / "beta").symlink_to(w["source"] / "beta")
    code, out, _ = run(w)
    assert code == 0 and str(legacy) not in out, out
    assert os.readlink(legacy / "beta") == str(w["source"] / "beta")


def test_undeclared_bucket_not_adopted(w):
    default_config(w)
    bucket = w["tmp"] / "undeclared"
    (bucket / "delta").mkdir(parents=True)
    (bucket / "delta/SKILL.md").write_text("delta\n")
    legacy = w["home"] / ".cursor/skills-cursor"
    legacy.mkdir(parents=True)
    (legacy / "delta").symlink_to(bucket / "delta")
    per_file_dir(legacy / "epsilon", bucket / "delta", names=("SKILL.md",))
    code, out, _ = run(w)
    assert code == 0
    assert line_for(out, legacy / "delta").startswith("skip"), out
    assert os.readlink(legacy / "delta") == str(bucket / "delta")
    assert (legacy / "epsilon/SKILL.md").is_symlink()
    assert not any(e["dest"].startswith(str(legacy)) for e in ledger(w))
    assert run(w)[0] == 0 and os.readlink(legacy / "delta") == str(bucket / "delta")


def test_vercel_relative_link_untouched(w):
    default_config(w)
    agents = w["home"] / ".agents/skills/impeccable"
    agents.mkdir(parents=True)
    (agents / "SKILL.md").write_text("impeccable\n")
    dest = w["home"] / ".claude/skills/impeccable"
    dest.parent.mkdir(parents=True)
    dest.symlink_to("../../.agents/skills/impeccable")
    code, out, _ = run(w)
    assert code == 0 and line_for(out, dest).startswith("skip"), out
    code, out, _ = run(w, "status")
    assert code == 0 and line_for(out, dest).startswith("skip"), out
    for _ in range(2):
        assert run(w)[0] == 0
    assert os.readlink(dest) == "../../.agents/skills/impeccable"
    assert str(dest) not in {e["dest"] for e in ledger(w)}


def test_crash_recovery_adopts_matching_link(w):
    default_config(w)
    dest = w["home"] / ".claude/skills/beta"
    dest.parent.mkdir(parents=True)
    dest.symlink_to(w["source"] / "beta")
    assert not w["ledger"].exists()
    code, out, err = run(w)
    assert code == 0, err
    assert line_for(out, dest).startswith("adopt"), out
    assert str(dest) in {e["dest"] for e in ledger(w)}
    code, out, _ = run(w)
    assert code == 0 and line_for(out, dest).startswith("noop"), out


def test_adopted_link_retargets_and_unwanted_one_is_removed(w):
    default_config(w, harnesses=("claude",))
    old_copy = w["source"] / "alpha"  # an old linker linked alpha from the source; agent-tools wins now
    old_copy.mkdir()
    (old_copy / "SKILL.md").write_text("source alpha\n")
    root = w["home"] / ".claude/skills"
    root.mkdir(parents=True)
    (root / "alpha").symlink_to(old_copy)
    (root / "zeta").symlink_to(w["source"] / "zeta")  # dangling: the skill left the source
    code, out, err = run(w)
    assert code == 0, err
    assert line_for(out, root / "alpha").startswith("retarget"), out
    assert line_for(out, root / "zeta").startswith("remove"), out
    assert os.readlink(root / "alpha") == str(w["root"] / "skills/alpha")
    assert not os.path.lexists(root / "zeta")
    assert {e["dest"] for e in ledger(w)} == {str(root / "alpha"), str(root / "beta")}


def test_ledger_replace_is_atomic(w):
    path = w["ledger"]
    skills.save_ledger(path, {"version": 1, "links": []})
    calls = []
    real_replace = os.replace

    def counting_replace(src, dst):
        calls.append((src, dst))
        return real_replace(src, dst)

    os.replace = counting_replace
    try:
        skills.save_ledger(path, {"version": 1, "links": [{"dest": "/d", "target": "/t"}]})
    finally:
        os.replace = real_replace
    assert len(calls) == 1 and Path(calls[0][1]) == path, calls
    assert Path(calls[0][0]).parent == path.parent
    assert sorted(p.name for p in path.parent.iterdir()) == [path.name]
    assert skills.load_ledger(path)["links"] == [{"dest": "/d", "target": "/t"}]


# --- Prefixes (0178) ---------------------------------------------------------------------------

def prefixed_world(w: dict, agt_prefix: str | None = None) -> None:
    """Add codex (named by SKILL.md) and dsh (no ':' in names) to the temp manifest, mark claude
    and cursor as named by folder, give alpha every harness, and give beta a frontmatter name."""
    manifest = w["root"] / "manifest.toml"
    text = manifest.read_text()
    for harness in ("claude", "cursor"):
        head = f'[harness.{harness}]\nskill_root = "~/.{harness}/skills"\n'
        text = text.replace(head, head + 'skill_name = "folder"\n')
    text = text.replace('engines = ["claude", "cursor"]', 'engines = ["claude", "cursor", "codex", "dsh"]')
    text += '[harness.codex]\nskill_root = "~/.codex/skills"\n[harness.dsh]\nskill_root = "~/.dsh/skills"\nprefix_separator = "-"\n'
    if agt_prefix:
        text = f'[skills]\nprefix = "{agt_prefix}"\n' + text
    manifest.write_text(text)
    (w["source"] / "beta/SKILL.md").write_text("---\nname: beta\n---\nbeta\n")


def prefixed_config(w: dict, harnesses, prefix: str | None = "amskills", extra: str = "") -> None:
    names = ", ".join(f'"{h}"' for h in harnesses)
    line = f'prefix = "{prefix}"\n' if prefix else ""
    write_config(w, f'harnesses = [{names}]\n[[skills.source]]\npath = "{w["source"]}"\n{line}{extra}')


def collected(w: dict):
    import tomllib
    from lib import user_config
    manifest = tomllib.loads((w["root"] / "manifest.toml").read_text())
    return skills.collect(manifest, user_config.load(w["config"]), w["config"], w["root"], w["home"])


def gen_dir(w: dict, harness: str, name: str) -> Path:
    return w["tmp"] / "state/agent-tools/generated-skills" / harness / name


def test_prefix_folder_harness_links_source(w):
    prefixed_world(w)
    prefixed_config(w, ["claude"])
    code, out, err = run(w)
    assert code == 0, err
    dest = w["home"] / ".claude/skills/amskills:beta"
    assert dest.is_symlink() and os.readlink(dest) == str(w["source"] / "beta")
    assert sorted(p.name for p in (w["home"] / ".claude/skills").iterdir()) == ["alpha", "amskills:beta"]


def test_prefix_frontmatter_harness_wants_generated(w):
    prefixed_world(w)
    prefixed_config(w, ["claude", "codex"])
    wants, _ = collected(w)
    by_dest = {want.dest: want for want in wants}
    codex = by_dest[w["home"] / ".codex/skills/amskills:beta"]
    assert codex.generated and codex.name == "amskills:beta"
    assert codex.target == gen_dir(w, "codex", "amskills:beta") and codex.skill == w["source"] / "beta"
    claude = by_dest[w["home"] / ".claude/skills/amskills:beta"]
    assert not claude.generated and claude.target == w["source"] / "beta"


def test_dsh_uses_hyphen(w):
    prefixed_world(w)
    prefixed_config(w, ["dsh"])
    wants, _ = collected(w)
    dests = {want.dest: want for want in wants}
    want = dests[w["home"] / ".dsh/skills/amskills-beta"]
    assert want.generated and want.name == "amskills-beta" and want.target == gen_dir(w, "dsh", "amskills-beta")


def test_manifest_prefix_for_agent_tools_skills(w):
    prefixed_world(w, agt_prefix="agt")
    prefixed_config(w, ["claude"], prefix=None)
    code, out, err = run(w)
    assert code == 0, err
    dest = w["home"] / ".claude/skills/agt:alpha"
    assert dest.is_symlink() and os.readlink(dest) == str(w["root"] / "skills/alpha")
    assert not os.path.lexists(w["home"] / ".claude/skills/alpha")


def test_no_frontmatter_skipped_only_where_generated(w):
    prefixed_world(w, agt_prefix="agt")  # alpha/SKILL.md has no frontmatter
    prefixed_config(w, ["claude", "codex"])
    wants, warnings = collected(w)
    dests = {want.dest for want in wants}
    assert w["home"] / ".claude/skills/agt:alpha" in dests
    assert not any(dest.parent == w["home"] / ".codex/skills" and "alpha" in dest.name for dest in dests)
    assert any("alpha" in warning and "codex" in warning for warning in warnings), warnings


def test_prefix_collision_on_installed_name(w):
    prefixed_world(w, agt_prefix="agt")
    other = w["tmp"] / "source2"
    (other / "alpha").mkdir(parents=True)
    (other / "alpha/SKILL.md").write_text("---\nname: alpha\n---\n")
    prefixed_config(w, ["claude"], extra=f'[[skills.source]]\npath = "{other}"\nprefix = "agt"\n')
    code, out, err = run(w)
    assert code == 0, err
    assert os.readlink(w["home"] / ".claude/skills/agt:alpha") == str(w["root"] / "skills/alpha")
    assert str(w["root"] / "skills/alpha") in err and str(other / "alpha") in err, err


def test_unprefixed_source_unchanged(w):
    prefixed_world(w)
    prefixed_config(w, ["claude", "codex", "dsh"], prefix=None)
    code, out, err = run(w)
    assert code == 0, err
    for harness in (".claude", ".codex", ".dsh"):
        assert os.readlink(w["home"] / harness / "skills/beta") == str(w["source"] / "beta")
    assert not (w["tmp"] / "state/agent-tools/generated-skills").exists()


def test_invalid_prefix_skips_source(w):
    prefixed_world(w)
    prefixed_config(w, ["claude"], prefix="Bad:x")
    code, out, err = run(w)
    assert code == 0, err
    assert not any("beta" in p.name for p in (w["home"] / ".claude/skills").iterdir())
    assert "invalid prefix" in err, err


def the_line(stdout: str, dest: Path) -> str:
    found = [line for line in stdout.splitlines() if f" {dest} -> " in line]
    assert len(found) == 1, (dest, stdout)
    return found[0]


def test_generated_install_builds_folders(w):
    prefixed_world(w)
    prefixed_config(w, ["claude", "codex", "dsh"])
    code, out, err = run(w)
    assert code == 0, err
    for harness, name in (("codex", "amskills:beta"), ("dsh", "amskills-beta")):
        dest, folder = w["home"] / f".{harness}/skills/{name}", gen_dir(w, harness, name)
        assert dest.is_symlink() and os.readlink(dest) == str(folder)
        assert (dest / "SKILL.md").read_text() == f"---\nname: {name}\n---\nbeta\n"
    generated_entries = [e for e in ledger(w) if e.get("generated")]
    assert {e["skill"] for e in generated_entries} == {str(w["source"] / "beta")}
    assert len(generated_entries) == 2


def test_generated_second_run_is_noop(w):
    prefixed_world(w)
    prefixed_config(w, ["claude", "codex", "dsh"])
    assert run(w)[0] == 0
    code, out, err = run(w)
    assert code == 0, err
    assert set(kinds(out)) == {"noop"}, out


def test_generated_regenerates_on_change(w):
    prefixed_world(w)
    prefixed_config(w, ["claude", "codex"])
    assert run(w)[0] == 0
    (w["source"] / "beta/SKILL.md").write_text("---\nname: beta\n---\nnew body\n")
    code, out, err = run(w, "status")
    assert code == 0, err
    assert the_line(out, w["home"] / ".codex/skills/amskills:beta").split()[0] == "stale"
    assert the_line(out, w["home"] / ".claude/skills/amskills:beta").split()[0] == "noop"
    code, out, err = run(w)
    assert code == 0, err
    assert the_line(out, w["home"] / ".codex/skills/amskills:beta").split()[0] == "regenerate"
    assert (gen_dir(w, "codex", "amskills:beta") / "SKILL.md").read_text() == "---\nname: amskills:beta\n---\nnew body\n"
    assert set(kinds(run(w)[1])) == {"noop"}


def test_generated_dry_run_builds_nothing(w):
    prefixed_world(w)
    prefixed_config(w, ["codex"])
    code, out, err = run(w, "install", "--dry-run")
    assert code == 0, err
    assert the_line(out, w["home"] / ".codex/skills/amskills:beta").split()[0] == "create"
    assert not (w["tmp"] / "state/agent-tools/generated-skills").exists()
    assert not os.path.lexists(w["home"] / ".codex/skills/amskills:beta")


def test_generated_removed_when_skill_gone(w):
    import shutil
    prefixed_world(w)
    prefixed_config(w, ["claude", "codex"])
    assert run(w)[0] == 0
    shutil.rmtree(w["source"] / "beta")
    code, out, err = run(w)
    assert code == 0, err
    for dest in (w["home"] / ".codex/skills/amskills:beta", w["home"] / ".claude/skills/amskills:beta"):
        assert not os.path.lexists(dest), dest
    assert not os.path.lexists(gen_dir(w, "codex", "amskills:beta"))
    assert sorted(p.name for p in (w["home"] / ".codex/skills").iterdir()) == ["alpha"]


def test_generated_line_names_source(w):
    prefixed_world(w)
    prefixed_config(w, ["codex"])
    code, out, err = run(w)
    assert code == 0, err
    assert str(w["source"] / "beta") in the_line(out, w["home"] / ".codex/skills/amskills:beta")


def test_generated_link_without_ledger_is_adopted(w):
    prefixed_world(w)
    prefixed_config(w, ["codex"])
    assert run(w)[0] == 0
    w["ledger"].unlink()
    code, out, err = run(w)
    assert code == 0, err
    assert the_line(out, w["home"] / ".codex/skills/amskills:beta").split()[0] == "adopt"
    assert any(e.get("generated") for e in ledger(w))


def test_generated_leftover_link_is_removed_after_ledger_loss(w):
    prefixed_world(w)
    prefixed_config(w, ["codex"])
    assert run(w)[0] == 0
    w["ledger"].unlink()
    prefixed_config(w, ["codex"], prefix=None)
    code, out, err = run(w)
    assert code == 0, err
    assert not os.path.lexists(w["home"] / ".codex/skills/amskills:beta")
    assert os.readlink(w["home"] / ".codex/skills/beta") == str(w["source"] / "beta")


def test_migrates_unprefixed_ledger(w):
    prefixed_world(w, agt_prefix=None)
    prefixed_config(w, ["claude", "codex", "dsh"], prefix=None)
    assert run(w)[0] == 0
    # A ledger written before prefixes existed: no skill or generated keys.
    old = json.loads(w["ledger"].read_text())
    old["links"] = [{k: v for k, v in e.items() if k in ("dest", "target", "source", "harnesses")} for e in old["links"]]
    w["ledger"].write_text(json.dumps(old))
    manifest = w["root"] / "manifest.toml"  # alpha has no frontmatter: agt:alpha in claude only
    manifest.write_text('[skills]\nprefix = "agt"\n' + manifest.read_text())
    prefixed_config(w, ["claude", "codex", "dsh"])
    code, out, err = run(w)
    assert code == 0, err
    home = w["home"]
    for dest in (home / ".claude/skills/beta", home / ".codex/skills/beta", home / ".dsh/skills/beta",
                 home / ".claude/skills/alpha", home / ".codex/skills/alpha", home / ".dsh/skills/alpha"):
        assert the_line(out, dest).split()[0] == "remove", out
        assert not os.path.lexists(dest)
    for dest in (home / ".claude/skills/amskills:beta", home / ".codex/skills/amskills:beta",
                 home / ".dsh/skills/amskills-beta", home / ".claude/skills/agt:alpha"):
        assert the_line(out, dest).split()[0] == "create", out
    assert {Path(e["dest"]).name for e in ledger(w)} == {"amskills:beta", "amskills-beta", "agt:alpha"}



def test_copied_marker_never_deletes_a_source_folder(w):
    # Review, critical: a source skill with a marker copied from a generated folder (cp -R)
    # is not a generated folder; removing an old link to it must leave it alone.
    prefixed_world(w)
    (w["source"] / "beta/.agt-source").write_text(json.dumps({"source": "/x", "name": "amskills:beta"}))
    (w["source"] / "beta/notes.md").write_text("user data\n")
    prefixed_config(w, ["codex"])
    skill_root = w["home"] / ".codex/skills"
    skill_root.mkdir(parents=True)
    os.symlink(w["source"] / "beta", skill_root / "beta")  # old unprefixed link, ledger lost
    code, out, err = run(w)
    assert (w["source"] / "beta/notes.md").is_file(), out
    assert (w["source"] / "beta/SKILL.md").is_file(), out


def test_removal_keeps_a_wanted_generated_folder(w):
    # Review, important: moving codex's skill root removes the old link; the folder the new
    # link points at must stay.
    prefixed_world(w)
    prefixed_config(w, ["codex"])
    assert run(w)[0] == 0
    prefixed_config(w, ["codex"], extra='[harness.codex]\nskill_root = "~/.agents/skills"\n')
    code, out, err = run(w)
    assert code == 0, err
    assert (w["home"] / ".agents/skills/amskills:beta/SKILL.md").is_file(), out
    assert not os.path.lexists(w["home"] / ".codex/skills/amskills:beta"), out


def test_stray_link_to_a_wanted_generated_folder_keeps_it(w):
    prefixed_world(w)
    prefixed_config(w, ["codex"])
    assert run(w)[0] == 0
    os.symlink(gen_dir(w, "codex", "amskills:beta"), w["home"] / ".codex/skills/my-alias")
    code, out, err = run(w)
    assert code == 0, err
    assert not os.path.lexists(w["home"] / ".codex/skills/my-alias"), out
    assert (w["home"] / ".codex/skills/amskills:beta/SKILL.md").is_file(), out


def test_prefixed_replacement_guards_a_legacy_removal(w):
    # Review, important: the legacy link waits for its replacement, which now has a prefixed name.
    prefixed_world(w)
    prefixed_config(w, ["cursor"])
    legacy = w["home"] / ".cursor/skills-cursor"
    legacy.mkdir(parents=True)
    os.symlink(w["source"] / "beta", legacy / "beta")
    current = w["home"] / ".cursor/skills"
    current.mkdir(parents=True)
    (current / "amskills:beta").write_text("in the way\n")
    code, out, err = run(w)
    assert code != 0, out
    assert (legacy / "beta").is_symlink(), out


def test_grouped_agent_tools_skills_install_adopt_and_retarget(w):
    import shutil

    shutil.rmtree(w["root"] / "skills/alpha")
    (w["root"] / "skills/meta/alpha").mkdir(parents=True)
    (w["root"] / "skills/meta/alpha/SKILL.md").write_text("---\nname: alpha\n---\nalpha\n")
    (w["root"] / "skills/inbox/inbox").mkdir(parents=True)
    (w["root"] / "skills/inbox/inbox/SKILL.md").write_text("---\nname: inbox\n---\ninbox\n")
    (w["root"] / "manifest.toml").write_text(
        '[skills]\nprefix = "agt"\n'
        '[harness.claude]\nskill_root = "~/.claude/skills"\nskill_name = "folder"\n'
        '[harness.codex]\nskill_root = "~/.codex/skills"\n'
        '[skill.alpha]\nfamily = "meta"\nengines = ["claude", "codex"]\n'
        '[skill.inbox]\nfamily = "inbox"\nengines = ["claude"]\n'
    )
    write_config(w, 'harnesses = ["claude", "codex"]\n')

    # Old unledgered links (flat skills/inbox before grouping, plus grouped skills/meta/alpha).
    claude = w["home"] / ".claude/skills"
    claude.mkdir(parents=True)
    os.symlink(w["root"] / "skills/inbox", claude / "agt:inbox")
    os.symlink(w["root"] / "skills/meta/alpha", claude / "agt:alpha")

    code, out, err = run(w)
    assert code == 0, err
    assert os.readlink(claude / "agt:inbox") == str(w["root"] / "skills/inbox/inbox")
    assert os.readlink(claude / "agt:alpha") == str(w["root"] / "skills/meta/alpha")
    assert (w["home"] / ".codex/skills/agt:alpha/SKILL.md").is_file()
    assert not os.path.lexists(w["home"] / ".claude/skills/alpha")

    # Second run is noop for all three links.
    code, out, err = run(w)
    assert code == 0 and kinds(out) == ["noop"] * 3, out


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
