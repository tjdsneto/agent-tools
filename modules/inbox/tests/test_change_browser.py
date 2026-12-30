"""Line comments on a change's diff page in a real headless Chrome, at phone and desktop width (0177 E-5).

Skipped when Chrome or Node is missing. Runs the web handler on a free port, not the live inbox."""
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from agent_inbox import store, web
from agent_inbox.validate import validate_request
from change_fixture import make_change
from limits import BROWSER

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "change.mjs"
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


@pytest.mark.parametrize("width", [390, 1280])
def test_line_comment_survives_a_reload_and_goes_with_request_changes(conn, monkeypatch, tmp_path, width):
    fx = make_change(tmp_path)
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", origin)
    entry = store.create_entry(
        conn, "ask",
        validate_request({"title": "Approve the change?", "control": {"type": "approve"}, "change": fx.field()}, "ask"),
        engine="claude", session_id="s-1",
    )
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"{origin}/e/{entry['id']}/change", str(width)],
            text=True, timeout=BROWSER, env={**os.environ, "CHROME": CHROME},
        )
    finally:
        server.shutdown()
    data = json.loads(out)
    for step in ("opened", "withBox", "withCard", "reloadFit"):
        assert data[step]["sw"] <= data[step]["w"] == width, (step, data[step])
    assert data["selected"] == [5, 6, 7]
    assert data["boxAt"] == "a.py:5\u20137"
    assert data["saved"] == ["a.py:5\u20137 why this?"]
    assert data["card"] == "a.py:5\u20137"
    assert data["reloaded"] == ["a.py:5\u20137 why this?"] and data["cardAfterReload"] == "why this?"
    assert data["landed"] == "/"
    answer = store.get_entry(conn, entry["id"])["answer"]
    assert answer["value"] == "revise" and answer["comment"] is None
    assert answer["comments"] == [
        {"path": "a.py", "side": "new", "start": 5, "end": 7, "commit": fx.c2, "text": "why this?"}
    ]


def test_comment_on_the_latest_commit_page_survives_a_reload(conn, monkeypatch, tmp_path):
    """R-5: a comment saved on the latest commit's own page still shows under those lines."""
    fx = make_change(tmp_path)
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", origin)
    entry = store.create_entry(
        conn, "ask",
        validate_request({"title": "Approve the change?", "control": {"type": "approve"}, "change": fx.field()}, "ask"),
        engine="claude", session_id="s-1",
    )
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"{origin}/e/{entry['id']}/change?commit={fx.c2}", "390", "1", "1"],
            text=True, timeout=BROWSER, env={**os.environ, "CHROME": CHROME},
        )
    finally:
        server.shutdown()
    data = json.loads(out)
    assert data["selected"] == [1]
    assert data["saved"] == ["b.md:1 why this?"]
    assert data["card"] == "b.md:1"
    assert data["reloaded"] == ["b.md:1 why this?"] and data["cardAfterReload"] == "why this?"
    comments = store.list_comments(conn, entry["id"])
    assert len(comments) == 1
    assert comments[0]["whole"] is False and comments[0]["commit"] == fx.c2
    assert comments[0]["path"] == "b.md" and comments[0]["start"] == 1


SPLIT_DRIVER = Path(__file__).parent / "browser" / "change_split.mjs"


def test_comments_on_both_sides_of_the_split_view_show_in_both_views(conn, monkeypatch, tmp_path):
    """0193: a comment made side by side sits on its own side, and the unified view shows it too."""
    fx = make_change(tmp_path)
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", origin)
    entry = store.create_entry(
        conn, "ask",
        validate_request({"title": "Approve the change?", "control": {"type": "approve"}, "change": fx.field()}, "ask"),
        engine="claude", session_id="s-1",
    )
    try:
        out = subprocess.check_output(
            ["node", str(SPLIT_DRIVER), f"{origin}/e/{entry['id']}/change"],
            text=True, timeout=BROWSER, env={**os.environ, "CHROME": CHROME},
        )
    finally:
        server.shutdown()
    data = json.loads(out)
    for step in ("opened", "withCards"):
        assert data[step]["sw"] <= data[step]["w"] == 1280, (step, data[step])
    assert data["phoneFit"]["sw"] <= data["phoneFit"]["w"] == 390
    assert data["shown"] == {"uni": False, "sbs": True, "tree": True}
    assert data["old5"] == {"at": ["old", "a.py:5"], "selected": [5]}
    assert data["new30"] == {"at": ["new", "a.py:30"], "selected": [30]}
    assert data["saved"] == ["a.py:5 old side", "a.py:30 new side"]
    assert data["split"] == [["sbs", "old", "old side"], ["sbs", "new", "new side"]]
    assert data["splitIds"] == ["sbs", "sbs"]
    assert data["reloaded"] == data["split"]
    assert data["treeTop"] == ["f-1", "location"] and data["treeAtB"] == ["f-2", "location"]
    assert data["closed"] == {"off": True, "tree": False, "expanded": "false", "list": True}
    assert data["closedAfterReload"] is True
    # 0194: the Changes tab gives the diff the width until List opens the feed list, and remembers that apart.
    assert data["paneAtOpen"] == {"collapsed": True, "pane": False, "tab": "Changes", "changesKey": None, "entryKey": None}
    assert data["paneOpened"] == {"collapsed": False, "pane": True, "tab": "Changes", "changesKey": "open", "entryKey": None}
    assert data["paneAfterReload"] == data["paneOpened"]
    assert data["storeChange"] == {"kept": True, "offered": True}
    assert data["unifiedTables"] == 0
    assert data["unified"] == [["uni", "across", "old side"], ["uni", "across", "new side"]]
    # At phone width the split choice still shows the unified table, and the links land there.
    assert data["phone"] == data["unified"] and data["phoneIds"] == ["uni", "uni"]
    comments = store.list_comments(conn, entry["id"])
    assert [(c["side"], c["start"], c["end"], c["text"]) for c in comments] == [
        ("old", 5, 5, "old side"), ("new", 30, 30, "new side"),
    ]
    assert all(c["path"] == "a.py" and c["whole"] for c in comments)
