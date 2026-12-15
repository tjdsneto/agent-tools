import _gcal


TIMED = {
    "id": "evt1",
    "summary": "Weekly sync — Team",
    "status": "confirmed",
    "start": {"dateTime": "2026-08-10T09:00:00-03:00"},
    "end": {"dateTime": "2026-08-10T09:30:00-03:00"},
    "hangoutLink": "https://meet.google.com/abc-defg-hij",
    "organizer": {"email": "lead@work.example", "displayName": "Alex"},
    "attendees": [
        {"email": "lead@work.example", "responseStatus": "accepted"},
        {"email": "me@work.example", "self": True, "responseStatus": "needsAction"},
    ],
}

ALL_DAY = {
    "id": "evt2",
    "summary": "PTO",
    "status": "confirmed",
    "start": {"date": "2026-08-20"},
    "end": {"date": "2026-08-22"},
}


def test_normalize_timed_event():
    e = _gcal.normalize_event("work", "Work", TIMED)
    assert e["account"] == "work"
    assert e["calendar"] == "Work"
    assert e["title"] == "Weekly sync — Team"
    assert e["start"] == "2026-08-10T09:00:00-03:00"
    assert e["all_day"] is False
    assert e["rsvp"] == "needsAction"
    assert e["meet_url"] == "https://meet.google.com/abc-defg-hij"
    assert e["organizer"] == "Alex"


def test_normalize_all_day_event():
    e = _gcal.normalize_event("personal", "Personal", ALL_DAY)
    assert e["all_day"] is True
    assert e["start"] == "2026-08-20"
    assert e["rsvp"] is None
    assert e["meet_url"] is None


def test_meet_url_from_conference_data():
    raw = dict(ALL_DAY)
    raw["conferenceData"] = {
        "entryPoints": [
            {"entryPointType": "phone", "uri": "tel:+55"},
            {"entryPointType": "video", "uri": "https://meet.google.com/xyz"},
        ]
    }
    assert _gcal.normalize_event("p", "c", raw)["meet_url"] == "https://meet.google.com/xyz"


def test_untitled_event_gets_placeholder():
    raw = {"id": "x", "start": {"date": "2026-01-01"}, "end": {"date": "2026-01-02"}}
    assert _gcal.normalize_event("p", "c", raw)["title"] == "(no title)"


def test_merge_sorts_across_accounts_all_day_first():
    work = _gcal.normalize_event("work", "Work", TIMED)      # 10 Aug, timed
    pto = _gcal.normalize_event("personal", "Personal", ALL_DAY)  # 20 Aug, all-day
    early = dict(work, start="2026-08-10T08:00:00-03:00", title="early")
    same_day_all_day = dict(pto, start="2026-08-10", end="2026-08-11", title="holiday")
    merged = _gcal.merge_events({"work": [work, early], "personal": [pto, same_day_all_day]})
    assert [e["title"] for e in merged] == ["holiday", "early", "Weekly sync — Team", "PTO"]
