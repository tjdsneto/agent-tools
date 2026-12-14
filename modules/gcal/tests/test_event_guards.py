import json

import pytest

import _gcal
import event


def test_dry_run_is_the_default_and_logs(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(_gcal, "DATA_DIR", tmp_path)
    monkeypatch.setattr(_gcal, "MUTATIONS_LOG", tmp_path / "mutations.log")
    # No credentials are mocked: if the dry-run path ever touched the API or
    # 1Password, this test would fail loudly.
    rc = event.main([
        "create", "--account", "personal", "--title", "Dentist",
        "--start", "2026-08-11T14:00", "--end", "2026-08-11T15:00",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert "DRY-RUN" in out and "--yes" in out

    entries = [json.loads(l) for l in
               (tmp_path / "mutations.log").read_text().splitlines()]
    assert entries[0]["action"] == "create"
    assert entries[0]["executed"] is False
    assert entries[0]["account"] == "personal"


def test_event_requires_single_account():
    with pytest.raises(SystemExit):
        event.main(["delete", "--account", "all", "--event-id", "x"])


def test_build_body_timed_and_all_day():
    import argparse
    import zoneinfo
    tz = zoneinfo.ZoneInfo("America/New_York")

    args = argparse.Namespace(title="T", description=None, attendees="a@x.com, b@y.com",
                              all_day=False, start="2026-08-11T14:00", end="2026-08-11T15:00")
    body = event.build_body(args, tz)
    assert body["start"] == {"dateTime": "2026-08-11T14:00:00-04:00"}
    assert body["attendees"] == [{"email": "a@x.com"}, {"email": "b@y.com"}]

    args = argparse.Namespace(title="PTO", description=None, attendees=None,
                              all_day=True, start="2026-08-20", end=None)
    body = event.build_body(args, tz)
    assert body["start"] == {"date": "2026-08-20"}
    assert body["end"] == {"date": "2026-08-20"}


def test_build_body_timed_without_end_aborts():
    import argparse
    import zoneinfo
    args = argparse.Namespace(title="T", description=None, attendees=None,
                              all_day=False, start="2026-08-11T14:00", end=None)
    with pytest.raises(SystemExit):
        event.build_body(args, zoneinfo.ZoneInfo("UTC"))
