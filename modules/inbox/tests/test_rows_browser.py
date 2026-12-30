"""Feed rows fit at 390px and 1280px: about line, two-line title, suggested line, exception chips and two-letter avatars.

Skipped when Chrome or Node is missing. Runs the web handler on a free port, not the live inbox."""
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
from psycopg.types.json import Jsonb

from agent_inbox import store, web
from agent_inbox.validate import validate_request
from limits import BROWSER

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "rows.mjs"
WIDTHS = (390, 1280)
CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}
LONG_TITLE = (
    "Can you set up a free Cursor CLI login so the resume experiment can run without spending "
    "money on a paid plan or a shared account?"
)
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


@pytest.fixture
def measured(conn, monkeypatch, fake_registry):
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    fake_registry.replies["topic-path"] = None
    source = {
        "kind": "ana-issue", "project": "ana", "id": "0079",
        "title": "Cursor resume experiment matrix",
    }
    options = [
        {"id": "a", "label": "Provide a zero-spend CLI setup", "recommended": True},
        {"id": "b", "label": "Defer the live matrix"},
    ]
    store.create_entry(
        conn, "ask",
        validate_request({
            "title": LONG_TITLE, "control": {"type": "choice", "options": options}, "source": source,
        }, "ask"),
        engine="claude", session_id="s-1", cwd="/x/ana",
    )
    store.create_entry(
        conn, "ask", validate_request({"title": "Second question from tools", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-2", cwd="/x/agent-tools",
    )
    held = store.create_entry(
        conn, "ask", validate_request({"title": "Held question", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-3", cwd="/x/agent-tools",
    )
    conn.execute(
        """UPDATE entries SET delivery = delivery || '{"reachability": "held", "reachable_at": "2026-11-24T02:10:00"}'
           WHERE id = %s""",
        (held["id"],),
    )
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"http://127.0.0.1:{server.server_address[1]}/", *map(str, WIDTHS)],
            text=True, env={**os.environ, "CHROME": CHROME}, timeout=BROWSER,
        )
    finally:
        server.shutdown()
        server.server_close()
    return {int(k): v for k, v in json.loads(out.strip().splitlines()[-1]).items()}


def test_rows_fit_phone_and_desktop_with_about_suggested_title_and_avatars(measured):
    for width in WIDTHS:
        m = measured[width]
        assert m["docW"] <= m["vw"], (width, m["docW"])
        rows = {r["title"]: r for r in m["rows"]}
        long = rows[LONG_TITLE]
        assert long["avatar"] == "An", (width, long["avatar"])
        assert "ana · 0079 Cursor resume experiment matrix" in long["about"].replace("\xa0", " "), (
            width, long["about"]
        )
        assert long["suggested"].startswith("Suggested: Provide a zero-spend CLI setup"), (width, long["suggested"])
        # The long title is clamped to two lines at both widths.
        line = long["lineHeight"]
        assert line * 1.8 <= long["titleHeight"] <= line * 2.1, (width, long["titleHeight"], line)
        assert long["row"]["left"] >= 0 and long["row"]["right"] <= m["vw"] + 1, (width, long["row"])
        for part in (long["aboutRect"], long["suggestedRect"]):
            assert part is not None and part["right"] <= long["row"]["right"] + 1, (width, part)

        second = rows["Second question from tools"]
        assert second["avatar"] == "Ag", (width, second["avatar"])
        assert second["suggested"] is None and second["chips"] == "", (width, second)

        held = rows["Held question"]
        assert held["chips"] == "Held until ~02:10", (width, held["chips"])
