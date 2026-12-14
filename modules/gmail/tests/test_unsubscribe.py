"""Header-parsing tests built from real headers that broke the first version."""
import pytest

import unsubscribe


def test_plain_header():
    got = unsubscribe.parse_unsub_targets(
        "<https://example.com/u?x=1>, <mailto:unsub@example.com>")
    assert got == {"http": "https://example.com/u?x=1",
                   "mailto": "mailto:unsub@example.com"}


def test_rfc2047_encoded_header_folded_across_lines():
    """Shape of a real header from a retail sender's ESP. Structured headers
    should never be encoded-words, but senders do it anyway; parsing raw found
    nothing and the sender was wrongly reported as having no endpoint."""
    raw = ("=?us-ascii?Q?=3Chttps=3A=2F=2Fu12345=2Ect=2Eesp=2Eexample=2Flu?=\r\n"
           " =?us-ascii?Q?=2Funsubscribe=3Foc=3Du001=3E?=")
    got = unsubscribe.parse_unsub_targets(raw)
    assert got["http"] == "https://u12345.ct.esp.example/lu/unsubscribe?oc=u001"


def test_rfc2047_encoded_mailto():
    raw = "=?us-ascii?Q?=3Cmailto=3Aabc+def=40unsub=2Enewsletters=2Eexample=3E?="
    got = unsubscribe.parse_unsub_targets(raw)
    assert got["mailto"] == "mailto:abc+def@unsub.newsletters.example"
    assert got["http"] is None


def test_folded_plain_header_is_unfolded():
    raw = "<https://example.com/very/long/\r\n path?token=abc>"
    assert unsubscribe.parse_unsub_targets(raw)["http"].startswith("https://example.com")


@pytest.mark.parametrize("raw", ["", None, "garbage", "<>"])
def test_no_targets(raw):
    assert unsubscribe.parse_unsub_targets(raw) == {"http": None, "mailto": None}


def _entry(sender, ts, ok, method="rfc8058-one-click", result="HTTP 200", url="https://x/u"):
    return {"ts": ts, "sender": sender, "ok": ok, "method": method,
            "result": result, "url": url, "from_name": "N", "messages_at_time": 5}


def test_a_later_success_clears_an_earlier_failure():
    """Three senders were first mis-reported as having no endpoint (a parser bug)
    and later unsubscribed fine. They must not linger in the pending note."""
    journal = {"entries": [
        _entry("a@x.com", "2026-08-13T00:00:00+00:00", False,
               method="manual-required", result="not attempted", url=None),
        _entry("a@x.com", "2026-08-14T00:00:00+00:00", True),
    ]}
    assert unsubscribe.pending_by_sender(journal) == {}


def test_pending_keeps_the_latest_failure_per_sender():
    journal = {"entries": [
        _entry("b@x.com", "2026-08-13T00:00:00+00:00", False, result="HTTP 500"),
        _entry("b@x.com", "2026-08-14T00:00:00+00:00", False, result="HTTP 405"),
    ]}
    pending = unsubscribe.pending_by_sender(journal)
    assert pending["b@x.com"]["result"] == "HTTP 405"


def test_classify_maps_failures_to_a_next_step():
    assert unsubscribe.classify(_entry("a", "t", False, result="HTTP 405")) == "http-405"
    assert unsubscribe.classify(_entry("a", "t", False, result="HTTP 500")) == "http-failed"
    assert unsubscribe.classify(_entry("a", "t", False, method="manual-required",
                                       url="mailto:x@y.z")) == "mailto-only"
    assert unsubscribe.classify(_entry("a", "t", False, method="manual-required",
                                       url=None)) == "no-endpoint"
    # Every classification must have advice attached, or the note is useless.
    for kind in ("http-405", "http-failed", "mailto-only", "no-endpoint", "ignored"):
        assert unsubscribe.NEXT_STEPS[kind]


def test_note_is_generated_and_says_so():
    note = unsubscribe.render_note({
        "c@x.com": _entry("c@x.com", "2026-08-14T00:00:00+00:00", False, result="HTTP 405")})
    assert "do not hand-edit" in note
    assert "c@x.com" in note and "HTTP 405" in note


def test_empty_note_is_explicit_rather_than_blank():
    assert "Nothing pending" in unsubscribe.render_note({})


def test_every_classification_has_a_next_step():
    """An https link without one-click classifies as `http-no-oneclick`; the
    pending summary looks its advice up by key, so a missing key crashed it."""
    kinds = {
        unsubscribe.classify(_entry("a", "t", False, method="manual-required", url=url))
        for url in ("https://x/u", "mailto:x@y.z", None)
    } | {unsubscribe.classify(_entry("a", "t", False, result=r))
         for r in ("HTTP 405", "HTTP 500")}
    for kind in kinds:
        assert unsubscribe.NEXT_STEPS[kind]


def test_unsub_pending_lists_an_http_link_without_one_click(tmp_path, monkeypatch, capsys):
    import json

    import _gmail
    journal = tmp_path / "unsubscribes.json"
    journal.write_text(json.dumps({"entries": [
        _entry("c@x.com", "2026-08-14T00:00:00+00:00", False,
               method="manual-required", result="not attempted", url="https://x/u")]}))
    monkeypatch.setattr(_gmail, "DATA_DIR", tmp_path)
    monkeypatch.setattr(unsubscribe, "JOURNAL", journal)
    monkeypatch.setattr(unsubscribe, "PENDING_NOTE", tmp_path / "pending.md")
    assert unsubscribe.main(["unsub-pending"]) == 0
    out = capsys.readouterr().out
    assert "http-no-oneclick" in out and "c@x.com" in out


def _offline_unsubscribe(monkeypatch, headers_for):
    """Run `gmail unsubscribe` with the mailbox and classifier replaced."""
    import _gmail

    class _Conn:
        def logout(self):
            pass

    monkeypatch.setattr(_gmail, "connect", lambda cfg, account: _Conn())
    monkeypatch.setattr(_gmail, "purpose_of", lambda *a, **k: ("unclear", 0.0))
    monkeypatch.setattr(unsubscribe, "newest_bulk_headers",
                        lambda conn, sender: headers_for(sender))


def _headers(sender):
    return {"sender": sender, "from_email": sender, "from_name": "N", "list_id": "",
            "http": "https://x/u", "mailto": None, "one_click": True, "messages": 3}


def test_unsubscribe_refuses_account_shaped_addresses(monkeypatch, capsys):
    _offline_unsubscribe(monkeypatch, _headers)
    assert unsubscribe.main(["unsubscribe", "--from", "billing@vendor.example"]) == 0
    out = capsys.readouterr().out
    assert "REFUSED — account/security-shaped" in out
    assert "would POST" not in out


def test_unsubscribe_force_lets_an_account_shaped_address_through(monkeypatch, capsys):
    _offline_unsubscribe(monkeypatch, _headers)
    assert unsubscribe.main(["unsubscribe", "--from", "billing@vendor.example",
                             "--force"]) == 0
    out = capsys.readouterr().out
    assert "REFUSED" not in out
    assert "would POST: billing@vendor.example" in out and "DRY RUN" in out
