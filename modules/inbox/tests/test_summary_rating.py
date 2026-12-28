"""Thumbs up or down on an entry's summary (agent-tools 0191 R-10): stored like the review, returned by
`agt inbox get`, never sent to the asker."""
import json
import re

import pytest
from test_cli import out
from test_web import _get, _main, _open_ask, _post, http  # noqa: F401 (http is a fixture)

from agent_inbox import store
from agent_inbox.cli import main
from agent_inbox.errors import ConflictError, ValidationError


def _ask(conn) -> dict:
    e = _open_ask(conn)
    store.update_entry(conn, e["id"], {"summary": "The review passed.\n\nShip it on **Monday**."})
    return store.get_entry(conn, e["id"])


def _rate(http, entry: dict, rating: str, mark: str | None = None):
    mark = store.summary_mark(entry["summary"]) if mark is None else mark
    status, _, body = _post(http, f"/e/{entry['id']}/rating", f"rating={rating}&mark={mark}")
    return status, json.loads(body)


def _pressed(page: str) -> dict:
    return dict(re.findall(r'<button type="button" value="(up|down)" aria-pressed="(true|false)"', page))


def test_a_rating_is_saved_changed_and_cleared_and_shows_on_the_page(conn, http, capsys):
    e = _ask(conn)
    assert "summary_rating" not in e
    before = conn.execute("SELECT count(*) AS n FROM events WHERE entry_id = %s", (e["id"],)).fetchone()["n"]
    delivery = store.get_entry(conn, e["id"])["delivery"]
    for rating, up, down in (("down", "false", "true"), ("up", "true", "false"), ("", "false", "false")):
        assert _rate(http, e, rating) == (200, {"summary_rating": rating or None})
        assert _pressed(_get(http, f"/e/{e['id']}")[1]) == {"up": up, "down": down}
        assert main(["get", e["id"]]) == 0
        got = out(capsys)
        assert got.get("summary_rating") == (rating or None) and ("summary_rating" in got) is bool(rating)
    # Nothing for the asker: no event, no delivery, and the question is as it was.
    after = store.get_entry(conn, e["id"])
    assert conn.execute("SELECT count(*) AS n FROM events WHERE entry_id = %s", (e["id"],)).fetchone()["n"] == before
    assert (after["state"], after["thread"], after["delivery"], after["answer"]) == ("open", [], delivery, None)


def test_a_rating_keeps_the_text_it_was_given_to(conn, http):
    e = _ask(conn)
    _rate(http, e, "down")
    store.update_entry(conn, e["id"], {"summary": "Shorter."})
    new = store.get_entry(conn, e["id"])
    # The rewritten summary starts unrated, and the page of the old one cannot rate it by mistake.
    assert "summary_rating" not in new
    status, body = _rate(http, e, "up")
    assert status == 409 and "The summary changed" in body["error"]
    _rate(http, new, "up")
    rows = conn.execute("SELECT rating, summary, updated_at FROM summary_ratings WHERE entry_id = %s ORDER BY id", (e["id"],)).fetchall()
    assert [(r["rating"], r["summary"]) for r in rows] == [("down", e["summary"]), ("up", "Shorter.")]
    assert all(r["updated_at"] for r in rows)
    # Back to the old text: its rating is there again.
    store.update_entry(conn, e["id"], {"summary": e["summary"]})
    assert store.get_entry(conn, e["id"])["summary_rating"] == "down"


def test_what_cannot_be_rated_is_refused(conn, http):
    e = _ask(conn)
    assert _rate(http, e, "sideways")[0] == 400
    assert _rate(http, e, "up", mark="")[0] == 409
    assert _rate(http, {**e, "id": "x-q999"}, "up")[0] == 404
    assert conn.execute("SELECT count(*) AS n FROM summary_ratings").fetchone()["n"] == 0
    bare = _open_ask(conn)
    with pytest.raises(ValidationError, match="no summary"):
        store.rate_summary(conn, bare["id"], "up", store.summary_mark(""))
    page = _main(_get(http, f"/e/{bare['id']}")[1])
    assert 'class="rate"' not in page and "rate-fail" not in page
