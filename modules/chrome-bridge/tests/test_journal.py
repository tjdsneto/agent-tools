import datetime
import json
import pathlib
import sys

MODULE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE / "daemon"))

import journal  # noqa: E402

JAN = datetime.datetime(2026, 1, 15, 10, 30, 0, tzinfo=datetime.timezone.utc)
FEB = datetime.datetime(2026, 2, 1, 0, 0, 0, tzinfo=datetime.timezone.utc)


def test_append_writes_one_json_object_per_line(tmp_path):
    journal.append(tmp_path, {"event": "onCreated", "id": "5"}, now=JAN)
    journal.append(tmp_path, {"event": "onRemoved", "id": "6"}, now=JAN)

    lines = (tmp_path / "2026-01.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["event"] == "onCreated"
    assert first["ts"] == "2026-01-15T10:30:00.000000Z"


def test_append_rolls_over_by_month(tmp_path):
    journal.append(tmp_path, {"event": "a"}, now=JAN)
    journal.append(tmp_path, {"event": "b"}, now=FEB)
    assert (tmp_path / "2026-01.jsonl").exists()
    assert (tmp_path / "2026-02.jsonl").exists()


def test_append_never_drops_an_event_silently(tmp_path):
    blocked = tmp_path / "journal"
    blocked.write_text("i am a file, not a directory", encoding="utf-8")
    errors = tmp_path / "journal.errors"

    result = journal.append(blocked, {"event": "onCreated"}, errors_path=errors, now=JAN)

    assert result is None
    recorded = errors.read_text(encoding="utf-8")
    assert "onCreated" in recorded


def test_the_daemon_clock_wins_over_a_caller_supplied_ts(tmp_path):
    """The extension is a remote, untrusted clock. If a caller sends its own ts, the
    daemon's stamp must still be the one recorded, or journal ordering is forgeable."""
    journal.append(tmp_path, {"event": "onCreated", "ts": "1999-01-01T00:00:00Z"}, now=JAN)

    record = json.loads((tmp_path / "2026-01.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert record["ts"] == "2026-01-15T10:30:00.000000Z"


def test_read_since_returns_only_newer_records(tmp_path):
    journal.append(tmp_path, {"event": "old"}, now=JAN)
    journal.append(tmp_path, {"event": "new"}, now=FEB)

    got = journal.read_since(tmp_path, "2026-01-20T00:00:00Z")
    assert [r["event"] for r in got] == ["new"]


def test_read_since_with_no_journal_is_empty(tmp_path):
    assert journal.read_since(tmp_path / "nope", "2026-01-01T00:00:00Z") == []


def test_read_since_skips_corrupt_lines(tmp_path):
    """A truncated final line from a hard kill must not break every later read."""
    journal.append(tmp_path, {"event": "good"}, now=FEB)
    with (tmp_path / "2026-02.jsonl").open("a", encoding="utf-8") as handle:
        handle.write('{"event": "truncated"\n')

    got = journal.read_since(tmp_path, "2026-01-01T00:00:00Z")
    assert [r["event"] for r in got] == ["good"]


def test_stamps_are_fixed_width_so_string_order_matches_time_order(tmp_path):
    """The bug this guards: isoformat() drops ".ffffff" when microsecond == 0, and "."
    sorts below "Z", so a sub-second event would compare as earlier than a whole-second
    one in the same second."""
    whole = datetime.datetime(2026, 3, 1, 12, 0, 0, 0, tzinfo=datetime.timezone.utc)
    sub = datetime.datetime(2026, 3, 1, 12, 0, 0, 500000, tzinfo=datetime.timezone.utc)

    journal.append(tmp_path, {"event": "first"}, now=whole)
    journal.append(tmp_path, {"event": "second"}, now=sub)

    records = journal.read_since(tmp_path, "2026-01-01T00:00:00.000000Z")
    stamps = [r["ts"] for r in records]
    assert len(stamps[0]) == len(stamps[1]), "stamps must be fixed width"
    assert stamps == sorted(stamps), "string order must match chronological order"
    assert [r["event"] for r in records] == ["first", "second"]
