"""A file nothing places is drawn on the entry page itself, open above the answer (agent-tools 0191 R-4), in a
real headless Chrome. The frame's own document never loads here (a browser that blocks a sandboxed frame): the
page says so and links the files only the frame shows.

Skipped when Chrome or Node is missing. Runs the web and frame handlers on free ports, not the live inbox."""
import json
import os
import shutil
import struct
import subprocess
import threading
import zlib
from pathlib import Path

import pytest

from agent_inbox import artifacts, frame, store, web
from agent_inbox.validate import validate_request
from limits import BROWSER

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "unplaced.mjs"
CLIP = Path(__file__).parent / "fixtures" / "clip.mp4"  # 1 s of 160x90 H.264, made with ffmpeg's testsrc
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)
CHOICE = {"type": "choice", "options": [{"id": "a", "label": "Approve"}, {"id": "b", "label": "Hold"}]}


def _png(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    row = b"\x00" + bytes(rgb) * width
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(row * height, 9))
        + chunk(b"IEND", b"")
    )


def _serve(make):
    server = make("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_files_nothing_places_show_open_and_a_blocked_frame_links_its_own(conn, monkeypatch, tmp_path):
    ui, pic = _serve(web.make_server), _serve(frame.make_server)
    ui_origin = f"http://127.0.0.1:{ui.server_address[1]}"
    frame_origin = f"http://127.0.0.1:{pic.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", ui_origin)
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", frame_origin)
    for name, rgb in (("one.png", (37, 99, 235)), ("two.png", (22, 163, 74))):
        (tmp_path / name).write_bytes(_png(1200, 700, rgb))
    for name in ("clip.mp4", "loose.mp4"):
        shutil.copy(CLIP, tmp_path / name)
    e = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Which of these defects are real?", "control": CHOICE,
            "html": '<h3>Q1</h3><video src="artifact:clip.mp4" controls></video><img src="artifact:one.png">',
        }, "ask"),
        engine="claude", session_id="s-unplaced",
        files=artifacts.to_items([str(tmp_path / n) for n in ("one.png", "clip.mp4", "two.png", "loose.mp4")], None),
    )
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"{ui_origin}/e/{e['id']}", f"*/h/{e['id']}?v=*"],
            text=True, timeout=BROWSER, env={**os.environ, "CHROME": CHROME},
        )
    finally:
        for server in (ui, pic):
            server.shutdown()
            server.server_close()
    data = json.loads(out.strip().splitlines()[-1])
    # The frame really failed: its document was blocked and it never grew.
    assert data["blocked"] and data["frameHeight"] == 0, data
    wide, narrow = data["wide"], data["narrow"]
    # Only what the html page leaves out, each with its name. Stored order: by name, for files attached in one call.
    for view, screen in ((wide, 1280), (narrow, 390)):
        assert view["names"] == ["loose.mp4", "two.png"], view
        assert not view["folded"] and view["aboveAnswer"], view
        assert [i["natural"] for i in view["imgs"]] == [1200] and view["imgs"][0]["shown"] > 0, view
        assert all(v["readyState"] >= 2 and v["error"] is None for v in view["vids"]), view
        assert view["tops"] == 2 and all(c["left"] >= 0 and c["right"] <= screen for c in view["cards"]), view
    assert data["fail"]["text"].startswith("The picture did not load."), data
    assert data["fail"]["links"] == ["Open it in a new tab", "clip.mp4", "one.png"], data
    assert data["pageErrors"] == [], data
