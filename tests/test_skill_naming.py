#!/usr/bin/env python3
"""Contract tests for agt skills' installed names and SKILL.md name rewrite."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.skills import naming  # noqa: E402


def test_installed_name():
    assert naming.installed_name("agent-inbox", "agt") == "agt:agent-inbox"
    assert naming.installed_name("agent-inbox", "agt", "-") == "agt-agent-inbox"
    assert naming.installed_name("agent-inbox", None) == "agent-inbox"


def test_valid_prefix():
    assert naming.valid_prefix("amskills") and naming.valid_prefix("a-1")
    assert not any(naming.valid_prefix(v) for v in ("", "-a", "A", "a:b", "a b", 3, None))


def test_rewrite_replaces_only_name():
    text = "---\nname: occams-razor\ndescription: x\n---\n\nbody name: occams-razor\n"
    expected = text.replace("name: occams-razor\n", "name: amskills:occams-razor\n", 1)
    assert naming.rewrite_name(text, "amskills:occams-razor") == expected


def test_rewrite_quoted_name():
    assert naming.rewrite_name('---\nname: "a"\n---\n', "p:a") == '---\nname: "p:a"\n---\n'
    assert naming.rewrite_name("---\nname: 'a'\n---\n", "p:a") == "---\nname: 'p:a'\n---\n"


def test_rewrite_keeps_crlf():
    assert naming.rewrite_name("---\r\nname: a\r\nx: 1\r\n---\r\n", "p:a") == "---\r\nname: p:a\r\nx: 1\r\n---\r\n"


def test_rewrite_ignores_nested_name():
    text = "---\nmeta:\n  name: inner\nname: a\n---\n"
    assert naming.rewrite_name(text, "p:a") == "---\nmeta:\n  name: inner\nname: p:a\n---\n"


def test_rewrite_refuses_without_frontmatter_or_name():
    assert naming.rewrite_name("alpha\n", "p:a") is None
    assert naming.rewrite_name("---\ndescription: x\n---\n", "p:a") is None
    assert naming.rewrite_name("---\nname: a\n", "p:a") is None  # no closing ---


if __name__ == "__main__":
    failed = 0
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            try:
                test()
            except Exception as exc:  # report every failing case, not only the first
                failed += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    if failed:
        sys.exit(1)
    print("OK test_skill_naming")
