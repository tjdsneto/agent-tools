"""Image attachments in a real headless Chrome: the frame's height follows the window, an image opens
full size in the entry's viewer, and a frame host that is down is said on the page.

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
DRIVER = Path(__file__).parent / "browser" / "images.mjs"
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)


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


def _shots(conn, tmp_path):
    """An html page that places two screenshots, and a third that nothing places."""
    colors = {"one.png": (37, 99, 235), "two.png": (22, 163, 74), "loose.png": (217, 119, 6)}
    for name, rgb in colors.items():
        (tmp_path / name).write_bytes(_png(1280, 800, rgb))
    return store.create_entry(
        conn, "post",
        validate_request({"title": "Two screenshots", "html": "{{artifact:one.png}}{{artifact:two.png}}"}, "post"),
        script="ana", files=artifacts.to_items([str(tmp_path / name) for name in colors], None),
    )


def _drive(*args):
    out = subprocess.check_output(
        ["node", str(DRIVER), *args], text=True, timeout=BROWSER, env={**os.environ, "CHROME": CHROME},
    )
    return json.loads(out.strip().splitlines()[-1])


def test_frame_height_follows_width_and_an_image_opens_full_size(conn, monkeypatch, tmp_path):
    ui, pic = _serve(web.make_server), _serve(frame.make_server)
    ui_origin = f"http://127.0.0.1:{ui.server_address[1]}"
    frame_origin = f"http://127.0.0.1:{pic.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", ui_origin)
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", frame_origin)
    e = _shots(conn, tmp_path)
    try:
        data = _drive(f"{ui_origin}/e/{e['id']}", f"{frame_origin}/h/{e['id']}", "full")
    finally:
        for server in (ui, pic):
            server.shutdown()
            server.server_close()
    assert data["frameErrors"] == [], data
    # Two 1280x800 cards at 1280 wide stand well over 1000px; at 390 they shrink with the width.
    assert data["wide"] > 1000, data
    assert data["narrow"] < data["wide"] * 0.5, data
    assert abs(data["wideAgain"] - data["wide"]) <= 4, data
    assert data["failShownWhenHealthy"] is False, data
    viewer = data["viewer"]
    assert viewer["open"] and viewer["image"] and viewer["textHidden"], viewer
    assert viewer["name"] == "one.png" and f"{frame_origin}/h/{e['id']}/a/one.png?h=" in viewer["src"], viewer
    assert viewer["openHref"] == viewer["src"], viewer
    # Its own size on a phone: wider than the screen and scrollable, inside a dialog that fits the screen.
    assert viewer["natural"] == 1280 and viewer["shown"] == 1280 and viewer["scrolls"], viewer
    assert viewer["left"] >= 0 and viewer["right"] <= 390, viewer
    fitted = data["fitted"]
    assert fitted["shown"] <= fitted["body"] and "Fitted · tap for actual size" in fitted["info"], fitted
    desktop = data["desktop"]
    assert desktop["open"] and desktop["fit"] and desktop["shown"] < 1280, desktop
    assert desktop["info"].endswith("Fitted · tap for actual size"), desktop
    assert data["pageErrors"] == [], data


def test_a_frame_host_that_is_down_is_said_on_the_page(conn, monkeypatch, tmp_path):
    ui = _serve(web.make_server)
    ui_origin = f"http://127.0.0.1:{ui.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", ui_origin)
    # Nothing listens on port 9 (discard) here, so the frame never loads.
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", "http://127.0.0.1:9")
    e = _shots(conn, tmp_path)
    try:
        data = _drive(f"{ui_origin}/e/{e['id']}", "-", "fail")
    finally:
        ui.shutdown()
        ui.server_close()
    assert data["shownAt1s"] is False, data
    assert data["shownAt6s"] is True, data
    assert data["text"].startswith("The picture did not load."), data
    assert data["links"] == ["Open it in a new tab", "one.png", "two.png"], data
