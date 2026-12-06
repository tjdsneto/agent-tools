from agent_inbox import store
from agent_inbox.validate import validate_request

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}


def test_list_reviews_returns_entry_context(conn):
    e = store.create_entry(
        conn, "ask", validate_request({"title": "Nightly wording?", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    store.save_review(conn, e["id"], "mixed", "faltou o texto na pagina", ["context", "digest"])
    rows = store.list_reviews(conn)
    assert rows[0]["entry"] == e["id"]
    assert rows[0]["verdict"] == "mixed"
    assert rows[0]["tags"] == ["context", "digest"]
    assert rows[0]["title"] == "Nightly wording?"
    assert rows[0]["url"].endswith(f"/e/{e['id']}")
    assert store.list_reviews(conn, verdicts=["failed"]) == []
    assert store.list_reviews(conn, tags=["digest"])[0]["entry"] == e["id"]
