"""Cordis profile overlay must keep non-managed sequence entries."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

PLUGIN_DIR = Path(__file__).resolve().parents[1] / "plugin" / "dsh"


def _load():
    spec = importlib.util.spec_from_file_location(
        "merge_cordis_patch", PLUGIN_DIR / "merge_cordis_patch.py"
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def merge_mod():
    return _load()


STOCK = (
    "# Your patch layer for this dsh profile, applied after every bundle layer:\n"
    "# a top-level YAML array of loader patch entries (id-targeted config\n"
    "# overrides, disables, and insert lists; `!!js` expressions allowed).\n"
)

OTHER_ENTRY = (
    "- disable:\n"
    "    - some-stock-plugin\n"
)


def test_empty_gets_header_and_insert(merge_mod, tmp_path):
    plugin = tmp_path / "plugin" / "dsh"
    plugin.mkdir(parents=True)
    out = merge_mod.merge_cordis_patch("", plugin)
    assert "id: agent-registry" in out
    assert str(plugin.resolve()) in out
    assert out.startswith("# Your patch layer")


def test_comments_only_gets_header_and_insert(merge_mod, tmp_path):
    plugin = tmp_path / "dsh"
    plugin.mkdir()
    out = merge_mod.merge_cordis_patch(STOCK, plugin)
    assert "id: agent-registry" in out
    assert out.count("- insert:") == 1


def test_preserves_other_entries_when_body_starts_with_comment(merge_mod, tmp_path):
    """Reviewer fixture: stock comment header + a real patch must not be wiped."""
    plugin = tmp_path / "dsh"
    plugin.mkdir()
    existing = STOCK + "\n" + OTHER_ENTRY
    out = merge_mod.merge_cordis_patch(existing, plugin)
    assert "some-stock-plugin" in out
    assert "id: agent-registry" in out
    assert out.index("some-stock-plugin") < out.index("agent-registry")


def test_disable_mentioned_only_in_comment_is_not_a_patch(merge_mod, tmp_path):
    plugin = tmp_path / "dsh"
    plugin.mkdir()
    existing = "# disable: mentioned in a comment is not a patch\n"
    out = merge_mod.merge_cordis_patch(existing, plugin)
    assert "id: agent-registry" in out
    # No leftover "only comments" body besides stock header + insert.
    assert "- disable:" not in out


def test_replaces_managed_insert_keeps_siblings(merge_mod, tmp_path):
    plugin = tmp_path / "dsh"
    plugin.mkdir()
    old = tmp_path / "old-dsh"
    old.mkdir()
    existing = (
        STOCK
        + "\n"
        + OTHER_ENTRY
        + "\n"
        + merge_mod.insert_block(old)
    )
    out = merge_mod.merge_cordis_patch(existing, plugin)
    assert "some-stock-plugin" in out
    assert str(plugin.resolve()) in out
    assert str(old.resolve()) not in out
    assert out.count("id: agent-registry") == 1


def test_replaces_bare_insert_without_marker(merge_mod, tmp_path):
    plugin = tmp_path / "dsh"
    plugin.mkdir()
    existing = (
        STOCK
        + "\n"
        + OTHER_ENTRY
        + "\n"
        + "- insert:\n"
        "    - id: agent-registry\n"
        "      name: '/tmp/stale'\n"
    )
    out = merge_mod.merge_cordis_patch(existing, plugin)
    assert "some-stock-plugin" in out
    assert "/tmp/stale" not in out
    assert str(plugin.resolve()) in out


def test_insert_points_at_the_entry_file_not_the_directory(merge_mod, tmp_path):
    """Cordis imports `name` as ESM; a directory raises ERR_UNSUPPORTED_DIR_IMPORT."""
    plugin = tmp_path / "dsh"
    plugin.mkdir()
    (plugin / "index.js").write_text("export const name = 'agent-registry'\n")
    block = merge_mod.insert_block(plugin)
    assert block.rstrip().endswith("index.js'")
    assert merge_mod.entry_point(plugin) == (plugin / "index.js").resolve().as_posix()


def test_entry_point_accepts_a_file_without_appending_index_js(merge_mod, tmp_path):
    entry = tmp_path / "dsh" / "index.js"
    entry.parent.mkdir()
    entry.write_text("")
    assert merge_mod.entry_point(entry) == entry.resolve().as_posix()


def test_another_modules_insert_survives_both_merges(merge_mod, tmp_path):
    """Two managed inserts share a profile: each merge replaces only its own."""
    registry = tmp_path / "registry" / "index.js"
    guard = tmp_path / "guard" / "index.js"
    for entry in (registry, guard):
        entry.parent.mkdir()
        entry.write_text("")
    other = {"plugin_id": "secret-guard", "marker": "secret-guard Cordis plugin"}
    out = merge_mod.merge_cordis_patch(STOCK + "\n" + OTHER_ENTRY, registry)
    out = merge_mod.merge_cordis_patch(out, guard, **other)
    out = merge_mod.merge_cordis_patch(out, registry)
    out = merge_mod.merge_cordis_patch(out, guard, **other)
    assert "some-stock-plugin" in out
    assert out.count("id: agent-registry") == 1
    assert out.count("id: secret-guard") == 1
    assert out.count("- insert:") == 2
    assert str(registry.resolve()) in out and str(guard.resolve()) in out
    assert merge_mod.merge_cordis_patch(out, guard, **other) == out
