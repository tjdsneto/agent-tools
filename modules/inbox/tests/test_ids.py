from concurrent.futures import ThreadPoolExecutor
import json
import re

from agent_inbox import db, store
from agent_inbox.ids import NEW_ID_RE, code_for_project
from agent_inbox.validate import validate_request

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}


def _ask(conn, **kw):
    req = validate_request({"title": "Which split?", "control": CHOICE}, "ask")
    return store.create_entry(conn, "ask", req, engine="claude", session_id="s-1", **kw)


def _post(conn, **kw):
    req = validate_request({"title": "Note"}, "post")
    return store.create_entry(conn, "post", req, script="cron", **kw)


def test_new_ids_use_project_code_kind_and_number(conn, tmp_path, monkeypatch):
    store_path = tmp_path / "registry.json"
    root = tmp_path / "agent-tools"
    root.mkdir()
    store_path.write_text(json.dumps({
        "version": 1,
        "projects": [{"name": "agent-tools", "code": "at", "roots": [str(root)]}],
    }))
    monkeypatch.setenv("AGT_PROJECTS_STORE", str(store_path))
    ask = _ask(conn, cwd=str(root))
    post = _post(conn, cwd=str(root))
    other = _ask(conn, cwd=str(tmp_path / "scratch"))
    assert ask["id"] == "at-q1"
    assert post["id"] == "at-i2"
    assert other["id"] == "x-q1"
    assert NEW_ID_RE.fullmatch(ask["id"])


def test_lookup_ignores_case(conn):
    entry = _ask(conn)
    got = store.get_entry(conn, entry["id"].upper())
    assert got["id"] == entry["id"]


def test_moved_entry_keeps_its_id(conn, tmp_path, monkeypatch):
    store_path = tmp_path / "registry.json"
    a = tmp_path / "alpha"
    b = tmp_path / "beta"
    a.mkdir()
    b.mkdir()
    store_path.write_text(json.dumps({
        "version": 1,
        "projects": [
            {"name": "alpha", "code": "al", "roots": [str(a)]},
            {"name": "beta", "code": "be", "roots": [str(b)]},
        ],
    }))
    monkeypatch.setenv("AGT_PROJECTS_STORE", str(store_path))
    entry = _ask(conn, cwd=str(a))
    assert entry["id"] == "al-q1"
    conn.execute("UPDATE entries SET project = %s WHERE id = %s", (str(b), entry["id"]))
    moved = store.get_entry(conn, entry["id"])
    assert moved["id"] == "al-q1"
    assert moved["asker"]["project"] == str(b)
    nxt = _ask(conn, cwd=str(b))
    assert nxt["id"] == "be-q1"


def test_concurrent_creates_get_distinct_increasing_numbers(conn, inbox_db):
    def one(i: int) -> str:
        c = db.connect()
        try:
            return _ask(c)["id"]
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(one, range(20)))
    assert len(ids) == len(set(ids))
    numbers = []
    for eid in ids:
        match = re.fullmatch(r"x-q([1-9][0-9]*)", eid)
        assert match, eid
        numbers.append(int(match.group(1)))
    assert sorted(numbers) == list(range(1, 21))


def test_unregistered_folder_uses_reserved_x(conn, tmp_path):
    assert code_for_project(str(tmp_path)) == "x"
