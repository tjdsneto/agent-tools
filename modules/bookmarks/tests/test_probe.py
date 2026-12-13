"""Unit-level checks on the checksum probe. The probe's *verdict* was confirmed live
against a real Chrome (2026-08-06, see README); these keep its seeding and verdict
logic honest without launching a browser."""
import json
import pathlib
import sys

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import checksum_probe as probe  # noqa: E402


def test_seed_plants_marker_and_strips_checksum(tmp_path):
    bookmarks = probe.seed_profile(tmp_path)
    data = json.loads(bookmarks.read_text())
    assert "checksum" not in data
    assert data["roots"]["bookmark_bar"]["children"][0]["name"] == probe.MARKER
    # No stale backup for Chrome to restore the old tree from.
    assert not (tmp_path / "Default/Bookmarks.bak").exists()


def test_verdict_detects_a_kept_tree(tmp_path):
    bookmarks = probe.seed_profile(tmp_path)
    data = json.loads(bookmarks.read_text())
    data["checksum"] = "a" * 32          # what Chrome does on accept
    bookmarks.write_text(json.dumps(data))

    result = probe.verdict(bookmarks)
    assert result["kept_our_tree"] is True
    assert result["checksum_rebuilt"] is True
    assert result["checksum_len"] == 32


def test_verdict_detects_a_discarded_tree(tmp_path):
    bookmarks = probe.seed_profile(tmp_path)
    # What a rejection looks like: Chrome replaces the tree with its own default.
    bookmarks.write_text(json.dumps(
        {"roots": {"bookmark_bar": {"name": "Bookmarks bar", "children": []}}}
    ))
    result = probe.verdict(bookmarks)
    assert result["kept_our_tree"] is False
    assert result["checksum_rebuilt"] is False
