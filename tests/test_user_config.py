#!/usr/bin/env python3
"""Contract tests for per-user agent-tools configuration."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import user_config as config

MANIFEST = {
    "harness": {
        "claude": {"skill_root": "~/.claude/skills"},
        "cursor": {"skill_root": "~/.cursor/skills", "engines": {"cursor": {"binary": "agent"}}},
        "agy": {"skill_root": "~/.gemini/skills"},
    }
}


def test_config_path_xdg(home):
    assert config.config_path({"XDG_CONFIG_HOME": "/x"}, home) == Path("/x/agent-tools/config.toml")
    assert config.config_path({}, home) == home / ".config/agent-tools/config.toml"


def test_load_absent_is_none(home):
    assert config.load(home / "absent.toml") is None


def test_load_bad_toml_raises(home):
    path = home / "config.toml"
    path.write_text("harnesses = [")
    try:
        config.load(path)
    except config.ConfigError as exc:
        assert str(path) in str(exc)
    else:
        raise AssertionError("invalid TOML loaded")


def test_load_dangling_symlink_raises(home):
    path, target = home / "config.toml", home / "missing.toml"
    path.symlink_to(target)
    try:
        config.load(path)
    except config.ConfigError as exc:
        assert str(target) in str(exc)
    else:
        raise AssertionError("dangling symlink treated as absent")


def test_detect_by_binary_and_by_dir(home):
    (home / ".claude").mkdir()
    assert config.detect_harnesses(MANIFEST, home, lambda binary: "/bin/agent" if binary == "agent" else None) == [
        "claude", "cursor",
    ]


def test_enabled_config_order_and_unknown_dropped(home):
    assert config.enabled_harnesses(MANIFEST, {"harnesses": ["cursor", "nope", "claude"]}, home) == [
        "cursor", "claude",
    ]
    assert config.enabled_harnesses(MANIFEST, {}, home) == []


def test_root_override(home):
    cfg = {"harness": {"agy": {"skill_root": "~/x"}}}
    assert config.skill_root(MANIFEST, cfg, "agy", home) == home / "x"
    assert config.skill_root(MANIFEST, cfg, "claude", home) == home / ".claude/skills"


def test_relative_source_resolves_against_real_file(home):
    path = config.config_path({}, home)
    target = home / "repo/ai/agent-tools/config.toml"
    path.parent.mkdir(parents=True)
    target.parent.mkdir(parents=True)
    path.symlink_to(target)
    target.write_text('[[skills.source]]\npath = "../skills/shared"\n[instructions]\nclaude = "../CLAUDE.md"\n')
    cfg = config.load(path)
    assert config.sources(cfg, path) == [config.Source(home / "repo/ai/skills/shared", None)]
    assert config.instruction_files(cfg, path) == {"claude": home / "repo/ai/CLAUDE.md"}


def test_validate_unknown_engine_is_error_missing_path_is_warning(home):
    cfg = {
        "harnesses": ["unknown-list"],
        "harness": {"unknown-root": {"skill_root": "~/x"}},
        "skills": {"source": [{"path": "missing", "engines": ["unknown-source"]}]},
        "instructions": {"unknown-instructions": "instructions.md"},
    }
    errors, warnings = config.validate(MANIFEST, cfg, home / "config.toml")
    assert len(errors) == 4
    assert all(any(name in error for error in errors) for name in (
        "unknown-list", "unknown-root", "unknown-source", "unknown-instructions",
    ))
    assert len(warnings) == 1 and str(home / "missing") in warnings[0]


def test_unresolvable_or_relative_root_is_rejected_by_both(home):
    for value, message in (
        ("~nonexistent_agt_review_user/skills", "cannot expand ~ in ~nonexistent_agt_review_user/skills"),
        ("relative/skills", "expected an absolute path or one starting with ~"),
    ):
        cfg = {"harnesses": ["cursor"], "harness": {"cursor": {"skill_root": value}}}
        errors, _ = config.validate(MANIFEST, cfg, home / "config.toml", home)
        assert errors == [f"[harness.cursor].skill_root: {message}"], errors
        try:
            config.skill_root(MANIFEST, cfg, "cursor", home)
        except config.ConfigError as exc:
            assert str(exc) == errors[0]
        else:
            raise AssertionError(f"skill_root accepted {value}")
    cfg = {"harnesses": ["cursor"], "harness": {"cursor": {"skill_root": "/abs/skills"}}}
    assert config.validate(MANIFEST, cfg, home / "config.toml", home)[0] == []
    assert config.skill_root(MANIFEST, cfg, "cursor", home) == Path("/abs/skills")


def test_unexpandable_instruction_and_source_paths_are_errors(home):
    cfg = {
        "harnesses": ["claude"],
        "instructions": {"claude": "~nonexistent_agt_review_user/CLAUDE.md"},
        "skills": {"source": [{"path": "~nonexistent_agt_review_user/skills"}]},
    }
    errors, warnings = config.validate(MANIFEST, cfg, home / "config.toml", home)
    assert len(errors) == 2 and warnings == [], (errors, warnings)
    assert errors[0].startswith("[instructions].claude: ")
    assert errors[1].startswith("skills.source #1.path: ")


def test_source_prefix_read(home):
    path = home / "config.toml"
    path.write_text('[[skills.source]]\npath = "/a"\nprefix = "amskills"\n[[skills.source]]\npath = "/b"\n')
    cfg = config.load(path)
    assert [s.prefix for s in config.sources(cfg, path)] == ["amskills", None]


def test_bad_prefix_warns(home):
    cfg = {"harnesses": ["claude"], "skills": {"source": [{"path": str(home), "prefix": "A:b"}]}}
    errors, warnings = config.validate(MANIFEST, cfg, home / "config.toml")
    assert errors == []
    assert any("skills.source #1.prefix" in warning for warning in warnings), warnings


def test_missing_harnesses_key_warns(home):
    # An omitted key enables nothing (agent-tools 0121 review); say so instead of going quiet.
    errors, warnings = config.validate(MANIFEST, {"skills": {"source": []}}, home / "config.toml", home)
    assert errors == [] and len(warnings) == 1 and warnings[0].startswith("harnesses: missing"), warnings
    assert config.enabled_harnesses(MANIFEST, {}, home) == []
    assert config.validate(MANIFEST, {"harnesses": []}, home / "config.toml", home) == ([], [])
    assert config.missing_harnesses(None) is None


def test_write_starter_never_overwrites(home):
    path = home / "nested/config.toml"
    assert config.write_starter(path, ["cursor", "claude"])
    assert config.load(path) == {"harnesses": ["cursor", "claude"]}
    old = path.read_bytes()
    assert not config.write_starter(path, ["agy"])
    link = home / "link.toml"
    link.symlink_to(path)
    assert not config.write_starter(link, ["agy"])
    assert link.readlink() == path and path.read_bytes() == old
    missing = home / "missing.toml"
    dangling = home / "dangling.toml"
    dangling.symlink_to(missing)
    assert not config.write_starter(dangling, ["agy"])
    assert dangling.readlink() == missing and not missing.exists()


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            with tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp).resolve()
                os.environ.update(HOME=tmp, XDG_CONFIG_HOME=str(home / "config"), XDG_STATE_HOME=str(home / "state"))
                test(home)
    print("OK test_user_config")
