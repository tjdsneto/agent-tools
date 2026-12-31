"""The Inbox's React pages in a real headless Chrome, for the browser tests.

`app` serves the built app, with the agent's frame beside it, on free ports: not the live inbox. Its open()
gives a page that runs Playwright steps, written as the body of an async function of `page` and `args`. One
Chrome serves a whole run. When the page closes, it must have logged no error and must not scroll sideways."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from agent_inbox import frame, web, webapp
from limits import BROWSER

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DRIVER = Path(__file__).parent / "browser" / "pages.mjs"
BUILT = Path(__file__).parents[1] / "web" / "dist"
PHONE, DESKTOP = (390, 844), (1280, 800)
WIDTHS = (PHONE, DESKTOP)
needs_the_app = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists() and (BUILT / "index.html").exists() and (BUILT.parent / "node_modules").exists()),
    reason="needs Node, Google Chrome and the built app: npm ci and npm run build in modules/inbox/web",
)


class Failed(AssertionError):
    pass


class Chrome:
    """The driver's process, one ask at a time."""

    def __init__(self):
        self.driver = subprocess.Popen(
            ["node", str(DRIVER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env={**os.environ, "CHROME": CHROME},
        )

    def ask(self, **asked):
        # Every step in the driver ends by itself. This is for a driver that does not.
        watch = threading.Timer(BROWSER, self.driver.kill)
        watch.start()
        try:
            self.driver.stdin.write(json.dumps(asked) + "\n")
            self.driver.stdin.flush()
            said = json.loads(self.driver.stdout.readline() or '{"failed": "the driver stopped"}')
        finally:
            watch.cancel()
        if "failed" in said:
            raise Failed(said["failed"])
        return said["gave"]


@pytest.fixture(scope="session")
def chrome():
    chrome = Chrome()
    yield chrome
    chrome.driver.stdin.close()
    chrome.driver.wait(timeout=BROWSER)


class Page:
    def __init__(self, chrome: Chrome, path: str):
        self.chrome, self.path = chrome, path
        self.errors: list[str] = []

    def run(self, steps: str, **args):
        """What the steps return."""
        return self.chrome.ask(run=steps, args=args)

    def see(self, look: str, **args):
        """What an expression gives inside the page itself."""
        return self.run(f"return page.evaluate((args) => {look}, args)", **args)

    def listens(self):
        """Waits until the page hears of changes, so that one made from here reaches it."""
        return self.see("window.listening")


class App:
    def __init__(self, chrome: Chrome, origin: str, frame_origin: str):
        self.chrome, self.origin, self.frame_origin = chrome, origin, frame_origin

    def open(self, entry: str | dict, size=DESKTOP, *, query="", ready="main h1", errors=(), **how):
        """An entry's page, once its title shows. `errors`: what it may log, in part."""
        path = f"/e/{entry if isinstance(entry, str) else entry['id']}{query}"
        width, height = size
        return _Open(self, path, {"width": width, "height": height, "scheme": "light", "touch": width < 600, **how}, ready, errors)


class _Open:
    def __init__(self, app: App, path: str, how: dict, ready: str, errors):
        self.app, self.path, self.how, self.ready, self.may = app, path, how, ready, errors

    def __enter__(self) -> Page:
        self.app.chrome.ask(open={"url": self.app.origin + self.path, **self.how})
        page = Page(self.app.chrome, self.path)
        page.run("await page.locator(args.ready).first().waitFor()", ready=self.ready)
        return page

    def __exit__(self, kind, *_):
        said = self.app.chrome.ask(close=True)
        if kind is None:
            assert [error for error in said["errors"] if not any(part in error for part in self.may)] == [], self.path
            assert said["sideways"] <= 0, (self.path, self.how["width"])


def _serve(make):
    server = make("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def app(conn, monkeypatch, chrome):
    ui, pic = _serve(web.make_server), _serve(frame.make_server)
    origin, frame_origin = (f"http://127.0.0.1:{server.server_address[1]}" for server in (ui, pic))
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", origin)
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", frame_origin)
    monkeypatch.setattr(webapp, "DIST", BUILT)
    # These tests open many pages, and each holds a database connection until the server notices it closed.
    monkeypatch.setattr(web, "STREAM_BEAT", 1)
    yield App(chrome, origin, frame_origin)
    for server in (ui, pic):
        server.shutdown()
        server.server_close()
