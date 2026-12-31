"""Tests for serve.py: the app icon, as the browser, a phone and the Cockpit ask for it."""
import os
import shutil
import struct
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import serve  # noqa: E402

WEB = Path(__file__).resolve().parent / "web"


class AppIcon(unittest.TestCase):
    """The page and its public files, as `npm run build` puts them in dist/."""

    def setUp(self):
        dist = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, dist)
        shutil.copytree(WEB / "public", dist, dirs_exist_ok=True)
        shutil.copy(WEB / "index.html", dist)
        for patch in (mock.patch.object(serve, "DIST", dist), mock.patch.dict(os.environ, {"SKILL_MANAGER_SERVE_QUIET": "1"})):
            patch.start()
            self.addCleanup(patch.stop)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{httpd.server_address[1]}"

    def get(self, path):
        with urllib.request.urlopen(self.url + path) as response:
            return response.headers["Content-Type"], response.read()

    def test_the_page_links_both_icons(self):
        head = self.get("/")[1].decode().split("</head>")[0]
        self.assertIn('<link rel="icon" type="image/svg+xml" href="/favicon.svg" />', head)
        self.assertIn('<link rel="apple-touch-icon" href="/apple-touch-icon.png" />', head)

    def test_the_icon_addresses_answer_with_an_image(self):
        # An unknown path answers with the page's HTML and a 200, so the type is what tells.
        for path, media_type, signature in (
            ("/favicon.svg", "image/svg+xml", b"<svg"),
            ("/apple-touch-icon.png", "image/png", b"\x89PNG\r\n\x1a\n"),
        ):
            with self.subTest(path):
                content_type, body = self.get(path)
                self.assertEqual(content_type, media_type)
                self.assertTrue(body.startswith(signature))

    def test_the_apple_touch_icon_is_a_square_without_alpha(self):
        # A phone and the Cockpit round the corners themselves.
        png = self.get("/apple-touch-icon.png")[1]
        width, height, depth, color_type = struct.unpack(">IIBB", png[16:26])
        self.assertEqual(width, height)
        self.assertGreaterEqual(width, 180)
        self.assertEqual((depth, color_type), (8, 2))
        self.assertNotIn(b"tRNS", png)


if __name__ == "__main__":
    unittest.main()
