"""One blocker, one row: open questions with the same `blocker` key show as one feed row and share one answer."""
import html
import re
import threading
from http.client import HTTPConnection
from urllib.parse import urlencode

import pytest

from agent_inbox import cli, db, grouping, store
from agent_inbox.errors import ValidationError
from agent_inbox.validate import validate_request
from agent_inbox.web import make_server
from limits import PATIENCE

CHOICE = {"type": "choice", "options": [{"id": "clean", "label": "I cleaned it"}, {"id": "wait", "label": "Wait"}]}
OTHER = {"type": "choice", "options": [{"id": "x", "label": "X"}, {"id": "y", "label": "Y"}]}
KEY = "ana:main-checkout-dirty"


def blocked_ask(conn, item, *, blocker=KEY, control=CHOICE, title=None):
    raw = {
        "title": title or f"Clean ana's main checkout so {item} can ship?", "control": control,
        "source": {"kind": "ana-issue", "project": "ana", "id": item, "title": f"Item {item}"},
    }
    if blocker is not None:
        raw["blocker"] = blocker
    return store.create_entry(
        conn, "ask", validate_request(raw, "ask"), script="autopilot",
        asker_identity={"agent": "shipper", "item": item},
    )


# --- the key ---------------------------------------------------------------------------------


def test_an_ask_carries_a_blocker_key():
    assert validate_request({"title": "T", "control": CHOICE, "blocker": KEY}, "ask")["blocker"] == KEY


@pytest.mark.parametrize("bad", ["", "two words", " lead", "a" * 121, 7, ["k"]])
def test_a_blocker_key_is_one_token(bad):
    with pytest.raises(ValidationError, match="blocker"):
        validate_request({"title": "T", "control": CHOICE, "blocker": bad}, "ask")


def test_a_post_takes_no_blocker():
    with pytest.raises(ValidationError, match="only a question"):
        validate_request({"title": "T", "blocker": KEY}, "post")


def test_the_store_keeps_the_key_and_lists_by_it(conn):
    a = blocked_ask(conn, "0080")
    blocked_ask(conn, "0081", blocker="agent-tools:baseline-red")
    blocked_ask(conn, "0082", blocker=None)
    assert store.get_entry(conn, a["id"])["blocker"] == KEY
    assert [row["id"] for row in store.list_entries(conn, blocker=KEY)] == [a["id"]]


def test_list_blocker_flag_finds_the_open_question(conn, capsys):
    a = blocked_ask(conn, "0080")
    blocked_ask(conn, "0081", blocker="other-key")
    assert cli.main(["list", "--blocker", KEY, "--state", "open", "--json"]) == 0
    out = capsys.readouterr().out
    assert a["id"] in out and "0081" not in out


def test_existing_database_gains_the_blocker_column_and_index(conn):
    conn.execute("ALTER TABLE entries DROP COLUMN IF EXISTS blocker")  # drops the index with it
    assert conn.execute("SELECT to_regclass('entries_blocker') AS t").fetchone()["t"] is None
    db.ensure_schema(conn)
    col = conn.execute(
        "SELECT 1 FROM information_schema.columns WHERE table_name = 'entries' AND column_name = 'blocker'"
    ).fetchone()
    assert col is not None
    assert conn.execute("SELECT to_regclass('entries_blocker') AS t").fetchone()["t"] is not None


# --- clustering (pure) -----------------------------------------------------------------------


def _row(rid, *, blocker=None, state="open", kind="ask", item=None):
    return {"id": rid, "kind": kind, "state": state, "blocker": blocker, "asker": {"item": item}, "title": rid}


def test_clusters_fold_open_questions_on_one_key_at_the_first_ones_place():
    rows = [_row("a"), _row("b", blocker="k"), _row("c"), _row("d", blocker="k"), _row("e", blocker="j")]
    out = grouping.clusters(rows)
    assert [(lead["id"], [m["id"] for m in members]) for lead, members in out] == [
        ("a", ["a"]), ("b", ["b", "d"]), ("c", ["c"]), ("e", ["e"]),
    ]


def test_only_open_questions_cluster():
    rows = [_row("a", blocker="k", state="answered"), _row("b", blocker="k"), _row("c", blocker="k", kind="post")]
    assert [len(members) for _, members in grouping.clusters(rows)] == [1, 1, 1]


def test_blocked_item_prefers_the_ana_item():
    assert grouping.blocked_item(_row("ib-1", item="0080")) == "0080"
    assert grouping.blocked_item({"id": "ib-2", "source": {"ref": "0081"}}) == "0081"
    assert grouping.blocked_item({"id": "ib-3"}) == "ib-3"


# --- one answer for the group ----------------------------------------------------------------


def test_blocked_with_lists_the_other_open_questions_on_the_key(conn):
    a, b, c = blocked_ask(conn, "0080"), blocked_ask(conn, "0081"), blocked_ask(conn, "0083")
    blocked_ask(conn, "0090", blocker="other")
    store.withdraw(conn, c["id"])
    assert [row["id"] for row in store.blocked_with(conn, store.get_entry(conn, a["id"]))] == [b["id"]]
    assert store.blocked_with(conn, store.get_entry(conn, blocked_ask(conn, "0091", blocker=None)["id"])) == []


def test_answer_blocker_answers_every_asker_on_the_key(conn):
    a, b, c = blocked_ask(conn, "0080"), blocked_ask(conn, "0081"), blocked_ask(conn, "0083")
    other = blocked_ask(conn, "0090", blocker="other")
    out = store.answer_blocker(conn, b["id"], "clean", comment="committed it", via="web")
    assert out["answered"] == [b["id"], a["id"], c["id"]] and out["skipped"] == []
    for e in (a, b, c):
        got = store.get_entry(conn, e["id"])
        assert got["state"] == "answered"
        assert got["answer"]["value"] == "clean" and got["answer"]["comment"] == "committed it"
    assert store.get_entry(conn, other["id"])["state"] == "open"


def test_answer_blocker_skips_a_question_that_cannot_take_the_answer(conn):
    a = blocked_ask(conn, "0080")
    odd = blocked_ask(conn, "0081", control=OTHER)
    out = store.answer_blocker(conn, a["id"], "clean", via="web")
    assert out["answered"] == [a["id"]]
    assert [s["entry"] for s in out["skipped"]] == [odd["id"]]
    assert store.get_entry(conn, odd["id"])["state"] == "open"


def test_cli_answer_all_blocked(conn, capsys):
    a, b = blocked_ask(conn, "0080"), blocked_ask(conn, "0081")
    assert cli.main(["answer", a["id"], "--value", "wait", "--all-blocked"]) == 0
    assert store.get_entry(conn, b["id"])["answer"]["value"] == "wait"


# --- the feed and the entry page -------------------------------------------------------------


@pytest.fixture
def http(conn):
    server = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[:2]
    server.shutdown()
    server.server_close()


def _get(http, path):
    c = HTTPConnection(*http, timeout=PATIENCE)
    c.request("GET", path)
    resp = c.getresponse()
    return resp.status, resp.read().decode()


def _post(http, path, body):
    c = HTTPConnection(*http, timeout=PATIENCE)
    c.request("POST", path, body=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    resp = c.getresponse()
    return resp.status, resp.getheader("Location"), resp.read().decode()


def _items(body: str) -> list[str]:
    return re.findall(r'<li class="item">.*?</li>', body, flags=re.S)


def test_the_feed_shows_one_row_per_blocker_with_a_count_and_the_blocked_items(conn, http, monkeypatch):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    a, b, c = blocked_ask(conn, "0080"), blocked_ask(conn, "0081"), blocked_ask(conn, "0083")
    lone = blocked_ask(conn, "0099", blocker="agent-tools:baseline-red")
    plain = blocked_ask(conn, "0100", blocker=None, title="Unrelated question?")
    status, body = _get(http, "/")
    assert status == 200
    rows = _items(body)
    assert len(rows) == 3  # the cluster, the lone blocker question, the plain one
    cluster = next(row for row in rows if a["id"] in row)
    assert '<span class="chip">3 questions</span>' in cluster
    assert f'value="{a["id"]},{b["id"]},{c["id"]}"' in cluster
    blocked = re.search(r'<p class="blocked".*?</p>', cluster, flags=re.S).group(0)
    assert [html.unescape(t) for t in re.findall(r">(\d{4})</a>", blocked)] == ["0080", "0081", "0083"]
    for e in (a, b, c):
        assert f'href="/e/{e["id"]}' in blocked
    for e in (lone, plain):
        row = next(row for row in rows if e["id"] in row)
        assert "questions</span>" not in row and 'class="blocked"' not in row


def test_withdrawing_the_cluster_row_withdraws_every_question_in_it(conn, http, monkeypatch):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    a, b = blocked_ask(conn, "0080"), blocked_ask(conn, "0081")
    status, location, _ = _post(http, "/batch", urlencode({"id": f"{a['id']},{b['id']}", "action": "withdraw"}))
    assert status == 303, location
    assert {store.get_entry(conn, e["id"])["state"] for e in (a, b)} == {"withdrawn"}


def test_the_entry_page_says_the_answer_goes_to_the_whole_group(conn, http, monkeypatch):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    a, b = blocked_ask(conn, "0080"), blocked_ask(conn, "0081")
    _, body = _get(http, f"/e/{a['id']}")
    notice = re.search(r'<div class="notice blocker">.*?</div>', body, flags=re.S).group(0)
    assert "1 other question waits on the same blocker" in notice
    assert f"<code>{KEY}</code>" in notice and "Your answer goes to all 2." in notice
    assert ">0080</a>" in notice and ">0081</a>" in notice
    _, lone = _get(http, f"/e/{blocked_ask(conn, '0099', blocker='solo')['id']}")
    assert 'class="notice blocker"' not in lone


def test_answering_the_grouped_question_delivers_to_every_asker(conn, http, monkeypatch):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    a, b, c = blocked_ask(conn, "0080"), blocked_ask(conn, "0081"), blocked_ask(conn, "0083")
    # The form carried the next feed row, which is in the group and is now answered: land on the feed.
    status, location, _ = _post(
        http, f"/e/{a['id']}/answer?next={b['id']}", urlencode({"value": "clean", "comment": "done"}),
    )
    assert status == 303 and location == "/"
    for e in (a, b, c):
        got = store.get_entry(conn, e["id"])
        assert got["state"] == "answered" and got["answer"]["value"] == "clean" and got["answer"]["via"] == "web"


def test_the_entry_pane_folds_the_blocker_too_and_marks_the_cluster_current(conn, http, monkeypatch):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    a, b, c = blocked_ask(conn, "0080"), blocked_ask(conn, "0081"), blocked_ask(conn, "0083")
    _, body = _get(http, f"/e/{b['id']}")
    pane = re.search(r'<nav class="pane".*?</nav>', body, flags=re.S).group(0)
    rows = _items(pane)
    assert len(rows) == 1 and 'aria-current="page"' in rows[0] and "3 questions" in rows[0]
    notice = re.search(r'<div class="notice blocker">.*?</div>', body, flags=re.S).group(0)
    assert re.findall(r">(\d{4})</a>", notice) == ["0080", "0081", "0083"]  # oldest first, not this one first
