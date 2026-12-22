#!/usr/bin/env python3
"""Contract tests for agt skills' generated folders. Every case runs in a temporary folder."""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.skills import generated, naming  # noqa: E402

SOURCE_MD = "---\nname: a\ndescription: x\n---\n\nbody\n"


def make_skill(tmp: Path) -> Path:
    skill = tmp / "src/a"
    (skill / "scripts").mkdir(parents=True)
    (skill / "scripts/run.sh").write_text("echo hi\n")
    (skill / "references").mkdir()
    (skill / "SKILL.md").write_text(SOURCE_MD)
    (skill / ".hidden").write_text("not linked\n")
    return skill


def test_build_layout(tmp: Path):
    skill, folder = make_skill(tmp), tmp / "out/p:a"
    generated.build(skill, folder, "p:a")
    assert not (folder / "SKILL.md").is_symlink()
    assert (folder / "SKILL.md").read_text() == naming.rewrite_name(SOURCE_MD, "p:a")
    for entry in ("scripts", "references"):
        assert (folder / entry).is_symlink() and os.readlink(folder / entry) == str(skill / entry)
    assert not os.path.lexists(folder / ".hidden")
    marker = json.loads((folder / generated.MARKER).read_text())
    assert marker == {
        "source": str(skill), "name": "p:a",
        "skill_md_sha256": generated.skill_md_hash(skill), "entries": ["references", "scripts"],
    }
    assert generated.read_marker(folder) == marker


def test_build_replaces_existing_folder(tmp: Path):
    skill, folder = make_skill(tmp), tmp / "out/p:a"
    generated.build(skill, folder, "p:a")
    (skill / "references").rmdir()
    (skill / "SKILL.md").write_text(SOURCE_MD.replace("body", "changed"))
    generated.build(skill, folder, "p:a")
    assert sorted(p.name for p in folder.iterdir()) == [generated.MARKER, "SKILL.md", "scripts"]
    assert "changed" in (folder / "SKILL.md").read_text()
    assert sorted(p.name for p in folder.parent.iterdir()) == ["p:a"]


def test_build_refuses_without_name(tmp: Path):
    skill, folder = make_skill(tmp), tmp / "out/p:a"
    (skill / "SKILL.md").write_text("no frontmatter\n")
    try:
        generated.build(skill, folder, "p:a")
    except ValueError:
        pass
    else:
        raise AssertionError("build accepted a SKILL.md without a name")
    assert not os.path.lexists(folder)


def test_build_refuses_to_replace_unmarked_folder(tmp: Path):
    skill, folder = make_skill(tmp), tmp / "out/p:a"
    folder.mkdir(parents=True)
    (folder / "keep.txt").write_text("someone else's\n")
    try:
        generated.build(skill, folder, "p:a")
    except OSError:
        pass
    else:
        raise AssertionError("build replaced a folder it did not make")
    assert (folder / "keep.txt").read_text() == "someone else's\n"


def test_is_current(tmp: Path):
    skill, folder = make_skill(tmp), tmp / "out/p:a"
    generated.build(skill, folder, "p:a")
    assert generated.is_current(folder, skill)
    (skill / "SKILL.md").write_text(SOURCE_MD + "more\n")
    assert not generated.is_current(folder, skill)
    generated.build(skill, folder, "p:a")
    (skill / "assets").mkdir()
    assert not generated.is_current(folder, skill)
    generated.build(skill, folder, "p:a")
    (folder / generated.MARKER).unlink()
    assert not generated.is_current(folder, skill)


def test_remove_only_marked_folders(tmp: Path):
    skill, folder = make_skill(tmp), tmp / "out/p:a"
    generated.build(skill, folder, "p:a")
    generated.remove(folder, root=tmp)
    assert not os.path.lexists(folder) and (skill / "scripts/run.sh").is_file()
    other = tmp / "out/other"
    other.mkdir()
    try:
        generated.remove(other, root=tmp)
    except OSError:
        pass
    else:
        raise AssertionError("remove deleted a folder without a marker")
    assert other.is_dir()


def test_remove_refuses_a_marked_folder_outside_the_root(tmp: Path):
    # A copy of a generated folder (cp -R) carries the marker but is not one.
    skill, folder = make_skill(tmp), tmp / "out/p:a"
    generated.build(skill, folder, "p:a")
    for root in (tmp / "elsewhere", tmp / "out"):
        try:
            generated.remove(folder, root=root)
        except OSError:
            pass
        else:
            raise AssertionError(f"remove deleted a folder outside {root}")
    assert (folder / "SKILL.md").is_file()


def test_generated_root_honours_xdg(tmp: Path):
    assert generated.generated_root({"XDG_STATE_HOME": "/s"}) == Path("/s/agent-tools/generated-skills")
    assert generated.generated_root({}, home=tmp) == tmp / ".local/state/agent-tools/generated-skills"


if __name__ == "__main__":
    failed = 0
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    test(Path(tmp).resolve())
                except Exception as exc:  # report every failing case, not only the first
                    failed += 1
                    print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    if failed:
        sys.exit(1)
    print("OK test_skill_generated")
