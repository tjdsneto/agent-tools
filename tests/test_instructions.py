#!/usr/bin/env python3
"""Contract tests for agt instructions. Every case runs in a temporary HOME."""
import contextlib
import io
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.skills import instructions  # noqa: E402


def make_world(tmp: Path) -> dict:
    """A temp agent-tools root (manifest with two harnesses' destinations) and source files."""
    home, root, repo = tmp / "home", tmp / "agent-tools", tmp / "repo"
    home.mkdir(parents=True)
    root.mkdir()
    (root / "manifest.toml").write_text(
        '[harness.claude]\nskill_root = "~/.claude/skills"\ninstruction = "~/.claude/CLAUDE.md"\n'
        '[harness.cursor]\nskill_root = "~/.cursor/skills"\ninstruction = "~/AGENTS.md"\n'
        '[harness.hermes]\nskill_root = "~/.hermes/skills"\n'
    )
    (repo / "claude").mkdir(parents=True)
    (repo / "claude/CLAUDE.md").write_text("claude rules\n")
    (repo / "cursor").mkdir()
    (repo / "cursor/rules.md").write_text("cursor rules\n")
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(tmp / "config"), XDG_STATE_HOME=str(tmp / "state"))
    assert Path.home() == home, "the installer would see the real HOME"
    return {"home": home, "root": root, "repo": repo, "tmp": tmp,
            "config": tmp / "config/agent-tools/config.toml"}


def write_config(w: dict, text: str) -> None:
    w["config"].parent.mkdir(parents=True, exist_ok=True)
    w["config"].write_text(text)


def claude_only(w: dict, harnesses=("claude", "cursor")) -> None:
    names = ", ".join(f'"{h}"' for h in harnesses)
    write_config(w, f'harnesses = [{names}]\n[instructions]\nclaude = "{w["repo"] / "claude/CLAUDE.md"}"\n')


def run(w: dict, *argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = instructions.main(list(argv) or ["install"], root=w["root"])
    return code, out.getvalue(), err.getvalue()


def kinds(stdout: str) -> list[str]:
    return [line.split()[0] for line in stdout.splitlines() if line]


def line_for(out: str, dest: Path) -> str:
    return next(l for l in out.splitlines() if str(dest) + " " in l)


def test_harness_without_entry_untouched(w):
    claude_only(w)
    agents = w["home"] / "AGENTS.md"
    agents.write_bytes(b"my own cursor rules\n")
    code, out, err = run(w)
    assert code == 0, err
    assert str(agents) not in out, out
    assert agents.read_bytes() == b"my own cursor rules\n" and not agents.is_symlink()
    assert not os.path.lexists(w["home"] / "AGENTS.md.backup")


def test_link_when_absent(w):
    claude_only(w)
    dest = w["home"] / ".claude/CLAUDE.md"
    code, out, err = run(w)
    assert code == 0, err
    assert kinds(out) == ["create"], out
    assert dest.is_symlink() and os.readlink(dest) == str(w["repo"] / "claude/CLAUDE.md")


def test_noop_when_same(w):
    claude_only(w)
    run(w)
    dest = w["home"] / ".claude/CLAUDE.md"
    code, out, _ = run(w)
    assert code == 0 and kinds(out) == ["noop"], out
    assert os.readlink(dest) == str(w["repo"] / "claude/CLAUDE.md")


def test_relative_link_to_same_file_is_noop(w):
    claude_only(w)
    dest = w["home"] / ".claude/CLAUDE.md"
    dest.parent.mkdir(parents=True)
    dest.symlink_to(os.path.relpath(w["repo"] / "claude/CLAUDE.md", dest.parent))
    text = os.readlink(dest)
    code, out, _ = run(w)
    assert code == 0 and kinds(out) == ["noop"], out
    assert os.readlink(dest) == text


def test_real_file_backed_up_once_then_linked(w):
    claude_only(w)
    dest = w["home"] / ".claude/CLAUDE.md"
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b"hand-written rules\n")
    code, out, err = run(w)
    assert code == 0, err
    assert kinds(out) == ["backup"], out
    backup = w["home"] / ".claude/CLAUDE.md.backup"
    assert backup.read_bytes() == b"hand-written rules\n" and not backup.is_symlink()
    assert dest.is_symlink() and os.readlink(dest) == str(w["repo"] / "claude/CLAUDE.md")
    assert (w["repo"] / "claude/CLAUDE.md").read_text() == "claude rules\n"
    assert sorted(p.name for p in dest.parent.iterdir()) == ["CLAUDE.md", "CLAUDE.md.backup"]
    code, out, _ = run(w)
    assert code == 0 and kinds(out) == ["noop"], out


def test_backup_not_overwritten(w):
    claude_only(w)
    dest = w["home"] / ".claude/CLAUDE.md"
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b"first\n")
    run(w)
    dest.unlink()
    dest.write_bytes(b"second\n")
    code, out, _ = run(w)
    assert code == 0
    line = line_for(out, dest)
    assert line.startswith("skip") and "backup" in line, line
    assert (w["home"] / ".claude/CLAUDE.md.backup").read_bytes() == b"first\n"
    assert dest.read_bytes() == b"second\n" and not dest.is_symlink()


def test_symlink_elsewhere_skipped(w):
    claude_only(w)
    dest = w["home"] / ".claude/CLAUDE.md"
    dest.parent.mkdir(parents=True)
    dest.symlink_to("/somewhere/else.md")
    code, out, _ = run(w)
    assert code == 0
    line = line_for(out, dest)
    assert line.startswith("skip") and "/somewhere/else.md" in line, line
    assert os.readlink(dest) == "/somewhere/else.md"
    assert not os.path.lexists(w["home"] / ".claude/CLAUDE.md.backup")


def test_directory_at_destination_skipped(w):
    claude_only(w)
    dest = w["home"] / ".claude/CLAUDE.md"
    dest.mkdir(parents=True)
    code, out, _ = run(w)
    assert code == 0 and line_for(out, dest).startswith("skip"), out
    assert dest.is_dir() and not dest.is_symlink()


def test_missing_source_skipped(w):
    write_config(w, f'harnesses = ["claude"]\n[instructions]\nclaude = "{w["repo"] / "nope.md"}"\n')
    code, out, _ = run(w)
    assert code == 0
    line = line_for(out, w["home"] / ".claude/CLAUDE.md")
    assert line.startswith("skip") and "not found" in line, line
    assert not os.path.lexists(w["home"] / ".claude")


def test_disabled_harness_untouched(w):
    write_config(w, f'harnesses = ["cursor"]\n[instructions]\nclaude = "{w["repo"] / "claude/CLAUDE.md"}"\n')
    code, out, _ = run(w)
    assert code == 0
    assert line_for(out, w["home"] / ".claude/CLAUDE.md").startswith("skip"), out
    assert not os.path.lexists(w["home"] / ".claude")


def test_harness_without_destination_skipped(w):
    write_config(w, f'harnesses = ["hermes"]\n[instructions]\nhermes = "{w["repo"] / "claude/CLAUDE.md"}"\n')
    code, out, _ = run(w)
    assert code == 0 and kinds(out) == ["skip"] and "hermes" in out, out


def test_relative_path_resolves_against_real_config(w):
    real = w["repo"] / "agent-tools/config.toml"
    real.parent.mkdir(parents=True)
    real.write_text('harnesses = ["claude", "cursor"]\n[instructions]\ncursor = "../cursor/rules.md"\n')
    w["config"].parent.mkdir(parents=True)
    w["config"].symlink_to(real)
    code, out, err = run(w)
    assert code == 0, err
    assert os.readlink(w["home"] / "AGENTS.md") == str(w["repo"] / "cursor/rules.md")
    assert w["config"].is_symlink() and real.read_text().startswith("harnesses")


def test_dry_run_changes_nothing(w):
    claude_only(w)
    dest = w["home"] / ".claude/CLAUDE.md"
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b"hand-written\n")
    code, out, _ = run(w, "install", "--dry-run")
    assert code == 0 and kinds(out) == ["backup"], out
    assert dest.read_bytes() == b"hand-written\n" and not dest.is_symlink()
    assert sorted(p.name for p in dest.parent.iterdir()) == ["CLAUDE.md"]


def test_no_config_does_nothing(w):
    (w["home"] / ".claude").mkdir()
    code, out, err = run(w)
    assert code == 0, err
    assert kinds(out) == [] and "no config" in err, (out, err)
    assert list((w["home"] / ".claude").iterdir()) == []
    assert not w["config"].exists()


def test_bad_config_and_usage(w):
    write_config(w, '[instructions]\nnope = "/x"\n')
    code, _, err = run(w)
    assert code == 1 and "nope" in err, err
    assert run(w, "bogus")[0] == 2
    assert run(w, "install", "--force")[0] == 2
    assert run(w, "--help")[0] == 0


def test_failed_link_exits_nonzero(w):
    claude_only(w)
    (w["home"] / ".claude").write_text("a file where the folder should be\n")
    code, _, err = run(w)
    assert code == 1 and ".claude" in err, (code, err)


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
    print("OK test_instructions")
