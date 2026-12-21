"""Tests for review's parsing and grouping — all offline, no mailbox."""
import datetime

import pytest

import review


def test_fetch_items_uses_peek_so_review_cannot_mark_mail_read():
    """The single most important property of review: a plain BODY[...] fetch
    sets \\Seen, silently marking every reviewed thread as read."""
    assert "BODY.PEEK[" in review.FETCH_ITEMS
    assert "BODY[" not in review.FETCH_ITEMS.replace("BODY.PEEK[", "")


def test_decode_header_value_handles_rfc2047_and_plain():
    assert review.decode_header_value("=?UTF-8?B?T2zDoSBtdW5kbw==?=") == "Olá mundo"
    assert review.decode_header_value("=?utf-8?q?Caf=C3=A9?=") == "Café"
    assert review.decode_header_value("plain subject") == "plain subject"
    # Folded headers arrive with embedded newlines and runs of spaces.
    assert review.decode_header_value("a\r\n   b") == "a b"
    assert review.decode_header_value("") == ""
    assert review.decode_header_value(None) == ""


def test_parse_sender_lowercases_address_and_decodes_name():
    name, addr = review.parse_sender('"=?UTF-8?B?QWxleA==?=" <Alex@Example.COM>')
    assert (name, addr) == ("Alex", "alex@example.com")
    assert review.parse_sender("bare@example.com")[1] == "bare@example.com"


def test_age_days_from_internaldate():
    now = datetime.datetime(2026, 8, 10, 12, 0, tzinfo=datetime.timezone.utc)
    assert review.age_days("03-Aug-2026 12:00:00 +0000", now=now) == 7
    assert review.age_days("10-Aug-2026 11:00:00 +0000", now=now) == 0
    # A clock-skewed future date must not produce a negative age.
    assert review.age_days("12-Aug-2026 12:00:00 +0000", now=now) == 0


def test_parse_fetch_pair_extracts_metadata_and_drops_system_labels():
    now = datetime.datetime(2026, 8, 10, 12, 0, tzinfo=datetime.timezone.utc)
    meta = (b'1 (UID 4321 X-GM-THRID 99 X-GM-LABELS (\\Inbox "Auto-Archive-1w") '
            b'INTERNALDATE "01-Aug-2026 09:30:00 +0000" FLAGS (\\Seen))')
    literal = (b"From: Newsletter <news@example.com>\r\n"
               b"Subject: =?UTF-8?B?T2zDoQ==?=\r\n\r\n")
    msg = review.parse_fetch_pair(meta, literal, now=now)
    assert msg["uid"] == "4321"
    assert msg["thread_id"] == "99"
    assert msg["from_email"] == "news@example.com"
    assert msg["subject"] == "Olá"
    assert msg["age_days"] == 9
    assert msg["unread"] is False
    # System labels (backslash-prefixed) are noise for review; user labels stay.
    assert msg["labels"] == ["Auto-Archive-1w"]


def test_parse_fetch_pair_marks_unread_when_seen_flag_absent():
    meta = b'1 (UID 7 INTERNALDATE "01-Aug-2026 09:30:00 +0000" FLAGS ())'
    msg = review.parse_fetch_pair(meta, b"From: a@b.c\r\n\r\n")
    assert msg["unread"] is True


def _msg(addr, age, unread=False, labels=()):
    return {"uid": "1", "thread_id": "1", "from_name": "N", "from_email": addr,
            "subject": "s", "age_days": age, "labels": list(labels), "unread": unread}


def test_group_by_sender_orders_by_volume_and_summarizes():
    messages = [
        _msg("a@x.com", 5), _msg("a@x.com", 30, unread=True, labels=["Auto-Archive-1w"]),
        _msg("a@x.com", 12),
        _msg("b@y.com", 2, unread=True),
    ]
    groups = review.group_by_sender(messages)
    assert [g["from_email"] for g in groups] == ["a@x.com", "b@y.com"]
    top = groups[0]
    assert top["count"] == 3
    assert top["unread"] == 1
    assert (top["newest_days"], top["oldest_days"]) == (5, 30)
    assert top["labels"] == ["Auto-Archive-1w"]


def test_group_by_sender_handles_missing_ages():
    groups = review.group_by_sender([_msg("a@x.com", None)])
    assert groups[0]["oldest_days"] is None


def test_render_reports_what_it_hid_rather_than_truncating_silently():
    messages = [_msg(f"s{i}@x.com", i + 1) for i in range(5)]
    groups = review.group_by_sender(messages)
    out = review.render(groups, len(messages), "personal", "me@x.com", limit=2)
    assert "5 messages, 5 senders" in out
    assert "3 more senders" in out and "3 messages" in out


@pytest.mark.parametrize("count", [0, 1])
def test_render_survives_tiny_inboxes(count):
    groups = review.group_by_sender([_msg("a@x.com", 1)] * count)
    out = review.render(groups, count, "personal", "me@x.com", limit=15)
    assert "Inbox review" in out
