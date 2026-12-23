"""An entry with an html page draws its pictures and clips on the entry page itself, in a real headless
Chrome, even when the frame's own document never loads (a browser that blocks a sandboxed frame).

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

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "gallery.mjs"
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


def test_pictures_and_clips_show_on_the_page_when_the_frame_does_not(conn, monkeypatch, tmp_path):
    ui, pic = _serve(web.make_server), _serve(frame.make_server)
    ui_origin = f"http://127.0.0.1:{ui.server_address[1]}"
    frame_origin = f"http://127.0.0.1:{pic.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", ui_origin)
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", frame_origin)
    for name, rgb in (("one.png", (37, 99, 235)), ("two.png", (22, 163, 74))):
        (tmp_path / name).write_bytes(_png(1200, 700, rgb))
    shutil.copy(CLIP, tmp_path / "clip.mp4")
    e = store.create_entry(
        conn, "ask",
        validate_request({
            "title": "Which of these defects are real?", "control": CHOICE,
            "html": '<h3>Q1</h3><video src="artifact:clip.mp4" controls></video><img src="artifact:one.png">',
        }, "ask"),
        engine="claude", session_id="s-gallery",
        files=artifacts.to_items([str(tmp_path / n) for n in ("one.png", "clip.mp4", "two.png")], None),
    )
    try:
        out = subprocess.check_output(
            ["node", str(DRIVER), f"{ui_origin}/e/{e['id']}", f"*/h/{e['id']}?v=*"],
            text=True, timeout=60, env={**os.environ, "CHROME": CHROME},
        )
    finally:
        for server in (ui, pic):
            server.shutdown()
            server.server_close()
    data = json.loads(out.strip().splitlines()[-1])
    # The frame really failed: its document was blocked and it never grew.
    assert data["blocked"] and data["frameHeight"] == 0, data
    wide, narrow = data["wide"], data["narrow"]
    # Stored order: by name, for files attached in one call.
    assert wide["names"] == ["clip.mp4", "one.png", "two.png"], wide
    assert [i["natural"] for i in wide["imgs"]] == [1200, 1200], wide
    assert all(v["readyState"] >= 2 and v["error"] is None for v in wide["vids"]), wide
    # A grid on a wide screen, one column on a phone, never wider than the screen.
    assert wide["tops"] == 1, wide
    assert narrow["tops"] == 3, narrow
    assert all(c["left"] >= 0 and c["right"] <= 390 for c in narrow["cards"]), narrow
    assert all(i["shown"] > 0 for i in narrow["imgs"]), narrow
    assert data["pageErrors"] == [], data
