import json
import pathlib
import shutil
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
FIX = pathlib.Path(__file__).resolve().parent / "fixtures/Bookmarks"
sys.path.insert(0, str(SCRIPTS))

import sync  # noqa: E402
from dupes import find_dupes, render  # noqa: E402


def write_tree(path, urls):
    """Minimal Chrome-format file: {folder: [url, ...]}."""
    children = []
    for folder, items in urls.items():
        kids = [{"type": "url", "name": u.rsplit("/", 1)[-1], "url": u} for u in items]
        if folder:
            children.append({"type": "folder", "name": folder, "children": kids})
        else:
            children.extend(kids)
    path.write_text(json.dumps(
        {"roots": {"bookmark_bar": {"name": "Bookmarks Bar", "children": children}}}
    ), encoding="utf-8")


@pytest.fixture
def data_dir(tmp_path):
    (tmp_path / "snapshots").mkdir()
    return tmp_path


def test_in_sync_when_nothing_changed(data_dir, tmp_path, monkeypatch):
    tree = {"": ["https://a.com", "https://b.com"]}
    for name in ("snapshots/2026-01-01-000000.json", "current.json"):
        write_tree(data_dir / name, tree)
    live = tmp_path / "Bookmarks"
    write_tree(live, tree)
    monkeypatch.setattr(sync, "chrome_path", lambda profile="Default": live)

    report = sync.status(data_dir=data_dir)
    assert report["verdict"] == "in-sync"
    assert report["counts"] == {"chrome": 2, "repo": 2, "base": 2,
                                "chrome_entries": 2, "repo_entries": 2}


def test_chrome_ahead_says_pull(data_dir, tmp_path, monkeypatch):
    base = {"": ["https://a.com"]}
    write_tree(data_dir / "snapshots/2026-01-01-000000.json", base)
    write_tree(data_dir / "current.json", base)
    live = tmp_path / "Bookmarks"
    write_tree(live, {"": ["https://a.com", "https://new.com"]})
    monkeypatch.setattr(sync, "chrome_path", lambda profile="Default": live)

    report = sync.status(data_dir=data_dir)
    assert report["verdict"] == "pull"
    assert report["chrome_since_pull"]["added"] == ["https://new.com"]
    assert sync.is_empty(report["repo_since_pull"])


def test_repo_edited_says_push(data_dir, tmp_path, monkeypatch):
    base = {"": ["https://a.com", "https://junk.com"]}
    write_tree(data_dir / "snapshots/2026-01-01-000000.json", base)
    write_tree(data_dir / "current.json", {"": ["https://a.com"]})  # pruned locally
    live = tmp_path / "Bookmarks"
    write_tree(live, base)
    monkeypatch.setattr(sync, "chrome_path", lambda profile="Default": live)

    report = sync.status(data_dir=data_dir)
    assert report["verdict"] == "push"
    assert report["repo_since_pull"]["removed"] == ["https://junk.com"]


def test_both_sides_changed_is_a_conflict(data_dir, tmp_path, monkeypatch):
    base = {"": ["https://a.com"]}
    write_tree(data_dir / "snapshots/2026-01-01-000000.json", base)
    write_tree(data_dir / "current.json", {"": ["https://a.com", "https://repo.com"]})
    live = tmp_path / "Bookmarks"
    write_tree(live, {"": ["https://a.com", "https://chrome.com"]})
    monkeypatch.setattr(sync, "chrome_path", lambda profile="Default": live)

    assert sync.status(data_dir=data_dir)["verdict"] == "conflict"


def test_moving_one_copy_of_a_duplicated_url_is_detected(data_dir, tmp_path, monkeypatch):
    # The blind spot of keying by URL alone: same URL in two folders, one copy moves.
    write_tree(data_dir / "snapshots/2026-01-01-000000.json",
               {"A": ["https://dupe.com"], "B": ["https://dupe.com"]})
    write_tree(data_dir / "current.json",
               {"A": ["https://dupe.com"], "B": ["https://dupe.com"]})
    live = tmp_path / "Bookmarks"
    write_tree(live, {"A": ["https://dupe.com"], "C": ["https://dupe.com"]})
    monkeypatch.setattr(sync, "chrome_path", lambda profile="Default": live)

    report = sync.status(data_dir=data_dir)
    assert report["verdict"] == "pull"
    assert report["chrome_since_pull"]["moved"] == ["https://dupe.com"]
    assert report["counts"]["chrome_entries"] == 2
    assert report["counts"]["chrome"] == 1


def test_folder_move_is_detected_not_counted_as_add(data_dir, tmp_path, monkeypatch):
    write_tree(data_dir / "snapshots/2026-01-01-000000.json", {"Old": ["https://a.com"]})
    write_tree(data_dir / "current.json", {"Old": ["https://a.com"]})
    live = tmp_path / "Bookmarks"
    write_tree(live, {"New": ["https://a.com"]})
    monkeypatch.setattr(sync, "chrome_path", lambda profile="Default": live)

    delta = sync.status(data_dir=data_dir)["chrome_since_pull"]
    assert delta["moved"] == ["https://a.com"]
    assert not delta["added"] and not delta["removed"]


def test_pre_apply_snapshots_are_not_pull_points(data_dir):
    (data_dir / "snapshots/2026-01-01-000000.json").write_text("{}")
    (data_dir / "snapshots/pre-apply-2026-06-01-000000.json").write_text("{}")
    assert sync.newest_snapshot(data_dir).name == "2026-01-01-000000.json"


def test_status_without_a_pull_is_a_clear_error(data_dir, tmp_path, monkeypatch):
    live = tmp_path / "Bookmarks"
    write_tree(live, {"": ["https://a.com"]})
    monkeypatch.setattr(sync, "chrome_path", lambda profile="Default": live)
    with pytest.raises(SystemExit, match="current.json"):
        sync.status(data_dir=data_dir)


def test_dupes_finds_repeated_urls_and_reports_places(tmp_path):
    src = tmp_path / "Bookmarks"
    write_tree(src, {"A": ["https://dupe.com"], "B": ["https://dupe.com"],
                     "C": ["https://unique.com"]})
    dupes = find_dupes(src)
    assert list(dupes) == ["https://dupe.com"]
    assert len(dupes["https://dupe.com"]) == 2
    text = render(dupes)
    assert "https://dupe.com" in text and "2×" in text
    assert "No duplicate URLs." in render({})


def test_dupes_finds_the_fixture_planted_duplicate():
    # The shared fixture carries "Example" + "Example dup" on the same URL.
    dupes = find_dupes(FIX)
    assert list(dupes) == ["https://example.com/"]
    assert {name for name, _ in dupes["https://example.com/"]} == {"Example", "Example dup"}


# ── chrome-bridge journal awareness ───────────────────────────────────────────

def _in_sync_fixture(data_dir, tmp_path, monkeypatch, snapshot="2026-01-01-000000.json"):
    tree = {"": ["https://a.com"]}
    for name in (f"snapshots/{snapshot}", "current.json"):
        write_tree(data_dir / name, tree)
    live = tmp_path / "Bookmarks"
    write_tree(live, tree)
    monkeypatch.setattr(sync, "chrome_path", lambda profile="Default": live)


def _write_journal(journal_dir, records):
    journal_dir.mkdir(parents=True, exist_ok=True)
    (journal_dir / "2026-06.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in records), encoding="utf-8"
    )


def test_status_counts_journal_events_by_kind(data_dir, tmp_path, monkeypatch):
    """The journal turns 'something changed' into 'what changed'."""
    _in_sync_fixture(data_dir, tmp_path, monkeypatch)
    journal_dir = tmp_path / "journal"
    _write_journal(journal_dir, [
        {"ts": "2026-06-01T10:00:00.000000Z", "event": "onCreated"},
        {"ts": "2026-06-01T10:00:01.000000Z", "event": "onCreated"},
        {"ts": "2026-06-01T10:00:02.000000Z", "event": "onMoved"},
    ])

    report = sync.status(data_dir=data_dir, journal_dir=journal_dir)
    assert report["journal"] == {"onCreated": 2, "onMoved": 1}


def test_status_without_a_journal_reports_none(data_dir, tmp_path, monkeypatch):
    """The bridge not being installed is a normal state, not an error."""
    _in_sync_fixture(data_dir, tmp_path, monkeypatch)
    report = sync.status(data_dir=data_dir, journal_dir=tmp_path / "absent")
    assert report["journal"] is None


def test_status_ignores_events_older_than_the_last_pull(data_dir, tmp_path, monkeypatch):
    _in_sync_fixture(data_dir, tmp_path, monkeypatch, snapshot="2026-06-01-120000.json")
    journal_dir = tmp_path / "journal"
    _write_journal(journal_dir, [
        {"ts": "2026-06-01T11:59:59.000000Z", "event": "onCreated"},   # before the pull
        {"ts": "2026-06-01T12:00:05.000000Z", "event": "onRemoved"},   # after
    ])

    report = sync.status(data_dir=data_dir, journal_dir=journal_dir)
    assert report["journal"] == {"onRemoved": 1}


def test_status_keeps_sub_second_events_from_the_pull_second(data_dir, tmp_path, monkeypatch):
    """Regression: journal stamps are fixed-width with microseconds and compared as
    strings. A bare `...:00Z` cutoff sorts ABOVE `...:00.500000Z` because "." < "Z", which
    would silently drop every event in the same second as the snapshot."""
    _in_sync_fixture(data_dir, tmp_path, monkeypatch, snapshot="2026-06-01-120000.json")
    journal_dir = tmp_path / "journal"
    _write_journal(journal_dir, [
        {"ts": "2026-06-01T12:00:00.500000Z", "event": "onCreated"},
    ])

    report = sync.status(data_dir=data_dir, journal_dir=journal_dir)
    assert report["journal"] == {"onCreated": 1}


def test_status_survives_a_truncated_journal_line(data_dir, tmp_path, monkeypatch):
    """A hard kill leaves a partial final line; that must not break status forever."""
    _in_sync_fixture(data_dir, tmp_path, monkeypatch)
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir(parents=True)
    (journal_dir / "2026-06.jsonl").write_text(
        '{"ts": "2026-06-01T10:00:00.000000Z", "event": "onCreated"}\n'
        '{"ts": "2026-06-01T10:00:01.000000Z", "event": "onMo\n',
        encoding="utf-8",
    )

    report = sync.status(data_dir=data_dir, journal_dir=journal_dir)
    assert report["journal"] == {"onCreated": 1}


def test_snapshot_ts_ignores_a_filename_it_cannot_parse():
    """Unparseable means 'summarise everything' — over-report, never under-report."""
    assert sync.snapshot_ts(None) is None
    assert sync.snapshot_ts(pathlib.Path("snapshots/not-a-timestamp.json")) is None
    assert sync.snapshot_ts(pathlib.Path("snapshots/2026-06-01-120000.json")) == (
        "2026-06-01T12:00:00.000000Z"
    )
