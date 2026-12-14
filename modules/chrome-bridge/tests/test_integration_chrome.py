"""End-to-end against a real Chrome. Opt-in: it launches a browser.

    CHROME_BRIDGE_E2E=1 modules/chrome-bridge/bin/chrome-bridge test -k integration -v

This is the ONLY coverage the extension JavaScript has — the module has no JS test runner by
design (adding one means Node, which this tool deliberately avoids), so if this is skipped, `sw.js`, `transport.js`,
`registry.js` and `features/bookmarks.js` are untested.

Chrome 151 mechanics that shape this test, all measured (see the module README's "Four
things that look wrong and are not"):

  * `--load-extension` is silently ignored, so the extension is loaded over CDP.
  * `Extensions.loadUnpacked` does NOT start the service worker; nothing runs until an
    event arrives, so we open a page that sends a runtime message.
  * The extension id is derived from the directory path, so loading a copy yields a
    different id — which is fine, the daemon is configured with whatever id we get back.

The extension is copied to a temp directory and the copy is modified (port, plus a wake
page). The tracked source is never touched, so a crashed test cannot leave the working
tree dirty or the shipped extension carrying a test affordance.
"""
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request

import pytest

TESTS = pathlib.Path(__file__).resolve().parent
ROOT = TESTS.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(ROOT / "daemon"))

import bridge  # noqa: E402
from _cdp import CDP, CDPError  # noqa: E402

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

pytestmark = [
    pytest.mark.skipif(
        not os.environ.get("CHROME_BRIDGE_E2E"),
        reason="set CHROME_BRIDGE_E2E=1 to run (launches a real Chrome)",
    ),
    pytest.mark.skipif(
        not pathlib.Path(CHROME).exists(), reason=f"no Chrome at {CHROME}"
    ),
]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def stage_extension(dest, port):
    """A modified copy of the real extension: our port, plus a wake page.

    The wake page is the only way to start a freshly-loaded service worker, and it must be
    web-accessible to be navigable. It exists ONLY in this copy — putting a
    web-accessible page in the shipped extension would let any site load it.
    """
    shutil.copytree(ROOT / "extension", dest)

    for name in ("transport.js", "popup/popup.js"):
        path = dest / name
        text = path.read_text(encoding="utf-8")
        assert "127.0.0.1:8787" in text, f"{name} no longer hardcodes the port; update this test"
        path.write_text(text.replace("127.0.0.1:8787", f"127.0.0.1:{port}"), encoding="utf-8")

    (dest / "wake.html").write_text(
        '<meta charset="utf-8"><title>wake</title><script src="wake.js"></script>',
        encoding="utf-8",
    )
    (dest / "wake.js").write_text(
        "chrome.runtime.sendMessage({ type: 'wake' })\n", encoding="utf-8"
    )
    manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
    manifest["web_accessible_resources"] = [
        {"resources": ["wake.html", "wake.js"], "matches": ["<all_urls>"]}
    ]
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def wait_for(predicate, timeout, what):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.25)
    raise AssertionError(f"timed out after {timeout}s waiting for {what}")


def get_health(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as res:
            return json.loads(res.read())
    except OSError:
        return None


def post_cmd(port, token, name, args=None, timeout=100):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/cmd?token={token}",
        data=json.dumps({"name": name, "args": args or {}}).encode(),
        method="POST",
        headers={"content-type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read())


@pytest.fixture
def live(tmp_path):
    """A throwaway Chrome with a staged copy of the extension, talking to a real daemon."""
    port = free_port()
    debug_port = free_port()
    ext_dir = tmp_path / "extension"
    stage_extension(ext_dir, port)

    profile = tmp_path / "chrome-profile"
    profile.mkdir()
    chrome = subprocess.Popen(
        [
            CHROME,
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--enable-unsafe-extension-debugging",
            f"--remote-debugging-port={debug_port}",
            "--window-size=900,600",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    cdp = None
    srv = None
    try:
        wait_for(
            lambda: _cdp_ready(debug_port), 30, "Chrome's devtools endpoint"
        )
        cdp = CDP(debug_port)
        ext_id = cdp.call("Extensions.loadUnpacked", {"path": str(ext_dir)})["id"]

        srv = bridge.make_server(
            data_dir=tmp_path / "data", extension_id=ext_id, port=port
        )
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        # loadUnpacked does not start the worker; a runtime message from this page does.
        cdp.call("Target.createTarget", {"url": f"chrome-extension://{ext_id}/wake.html"})

        health = wait_for(
            lambda: (get_health(port) or {}).get("last_poll_seconds_ago") is not None
            or (get_health(port) or {}).get("extension_parked"),
            30,
            "the extension to park a poll on the bridge",
        )
        assert health

        yield {
            "port": port,
            "token": srv.bridge_token,
            "data": tmp_path / "data",
            "ext_id": ext_id,
            "cdp": cdp,
        }
    finally:
        if cdp is not None:
            cdp.close()
        if srv is not None:
            srv.shutdown()
            srv.server_close()
        chrome.terminate()
        try:
            chrome.wait(timeout=20)
        except subprocess.TimeoutExpired:
            chrome.kill()


def _cdp_ready(debug_port):
    try:
        urllib.request.urlopen(
            f"http://127.0.0.1:{debug_port}/json/version", timeout=1
        ).read()
        return True
    except OSError:
        return False


def sw_session(cdp, ext_id):
    """A CDP session attached to the extension's running service worker."""
    target = wait_for(
        lambda: next(
            (
                t
                for t in cdp.targets()
                if t["type"] == "service_worker" and ext_id in t["url"]
            ),
            None,
        ),
        20,
        "the extension's service worker target",
    )
    session = cdp.attach(target["targetId"])
    cdp.call("Runtime.enable", {}, session_id=session)
    return session


def test_cli_command_reaches_the_real_extension(live):
    """CLI -> daemon -> parked poll -> registry dispatch -> reply -> CLI."""
    reply = post_cmd(live["port"], live["token"], "bookmarks.count")
    assert "error" not in reply, reply
    assert isinstance(reply["result"]["count"], int)


def test_bookmarks_tree_returns_a_real_tree(live):
    reply = post_cmd(live["port"], live["token"], "bookmarks.tree")
    assert "error" not in reply, reply
    roots = reply["result"]["tree"]
    assert roots and "children" in roots[0], "expected Chrome's root node with children"


def test_unknown_command_reports_an_error_rather_than_hanging(live):
    """The registry's unknown-command path, end to end — it must surface as an error
    reply, not a 90s timeout."""
    reply = post_cmd(live["port"], live["token"], "nope.does.not.exist", timeout=30)
    assert "error" in reply
    assert "unknown command" in reply["error"]


def test_a_real_bookmark_change_lands_in_the_journal(live):
    """The whole change-journal chain with nothing faked: a genuine chrome.bookmarks
    mutation fires the shipped onCreated listener, which POSTs to the daemon, which
    appends to the journal on disk.

    The mutation is driven by evaluating chrome.bookmarks.create *inside the service
    worker* rather than through a bridge command, because writing bookmarks over the
    bridge is deliberately not implemented until plan 2.
    """
    session = sw_session(live["cdp"], live["ext_id"])
    url = "https://journal-probe.test/one"

    result = live["cdp"].call(
        "Runtime.evaluate",
        {
            "expression": (
                "chrome.bookmarks.create("
                f"{{parentId: '1', title: 'journal probe', url: '{url}'}})"
            ),
            "awaitPromise": True,
            "returnByValue": True,
        },
        session_id=session,
    )
    assert result.get("exceptionDetails") is None, result

    journal_dir = live["data"] / "journal"

    def created_record():
        if not journal_dir.is_dir():
            return None
        for path in journal_dir.glob("*.jsonl"):
            for line in path.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                if record.get("event") == "onCreated" and record["node"].get("url") == url:
                    return record
        return None

    record = wait_for(created_record, 20, "the onCreated event to reach the journal")
    assert record["node"]["title"] == "journal probe"
    assert record["ts"].endswith("Z")


def test_a_removal_is_journalled_too(live):
    """onRemoved carries a removeInfo rather than a node, which is why the journal stores
    the payload unshaped."""
    session = sw_session(live["cdp"], live["ext_id"])
    url = "https://journal-probe.test/two"

    created = live["cdp"].call(
        "Runtime.evaluate",
        {
            "expression": (
                "chrome.bookmarks.create("
                f"{{parentId: '1', title: 'to remove', url: '{url}'}})"
                ".then(n => n.id)"
            ),
            "awaitPromise": True,
            "returnByValue": True,
        },
        session_id=session,
    )
    node_id = created["result"]["value"]
    assert node_id

    live["cdp"].call(
        "Runtime.evaluate",
        {
            "expression": f"chrome.bookmarks.remove('{node_id}')",
            "awaitPromise": True,
            "returnByValue": True,
        },
        session_id=session,
    )

    journal_dir = live["data"] / "journal"

    def removed_record():
        for path in journal_dir.glob("*.jsonl"):
            for line in path.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                if record.get("event") == "onRemoved" and record.get("id") == node_id:
                    return record
        return None

    assert wait_for(removed_record, 20, "the onRemoved event to reach the journal")


def test_the_daemon_refuses_a_foreign_origin_from_inside_the_browser(live):
    """The security property that matters, exercised by a real page in a real browser: a
    web page's fetch to the bridge must fail. Nothing in the unit suite can prove this,
    because urllib does not enforce CORS."""
    cdp = live["cdp"]
    page = cdp.call("Target.createTarget", {"url": "about:blank"})["targetId"]
    session = cdp.attach(page)
    cdp.call("Runtime.enable", {}, session_id=session)

    result = cdp.call(
        "Runtime.evaluate",
        {
            "expression": (
                f"fetch('http://127.0.0.1:{live['port']}/health')"
                ".then(r => 'READ:' + r.status).catch(e => 'BLOCKED:' + e.name)"
            ),
            "awaitPromise": True,
            "returnByValue": True,
        },
        session_id=session,
    )
    verdict = result["result"]["value"]
    assert verdict.startswith("BLOCKED"), (
        f"a web page was able to read the bridge: {verdict}"
    )

    # A plain connection failure also throws TypeError, so "the page failed" on its own
    # proves nothing. Show the SAME url is readable from the extension's own context: the
    # difference between the two is then attributable to the Origin check, not to the
    # daemon being unreachable.
    sw = sw_session(cdp, live["ext_id"])
    from_extension = cdp.call(
        "Runtime.evaluate",
        {
            "expression": (
                f"fetch('http://127.0.0.1:{live['port']}/health')"
                ".then(r => 'READ:' + r.status).catch(e => 'BLOCKED:' + e.name)"
            ),
            "awaitPromise": True,
            "returnByValue": True,
        },
        session_id=sw,
    )["result"]["value"]
    assert from_extension == "READ:200", (
        "the extension itself could not read /health, so the page's failure does not "
        f"demonstrate the Origin check: {from_extension}"
    )


def test_create_writes_a_bookmark_live_and_journals_it(live):
    """The one write plan 1 allows: additive create, applied to a running Chrome with no
    restart, proven by reading it back through a separate command — and it must land in the
    journal like any other change."""
    url = "https://create-probe.test/one"
    reply = post_cmd(
        live["port"], live["token"], "bookmarks.create",
        {"title": "create probe", "url": url},
    )
    assert "error" not in reply, reply
    assert reply["result"]["readback"]["url"] == url, "created node not readable back"
    node_id = reply["result"]["created"]["id"]

    # Visible to a *different* command, i.e. really in Chrome's tree, not just echoed.
    tree = post_cmd(live["port"], live["token"], "bookmarks.tree")["result"]["tree"]

    def contains(nodes):
        return any(
            n.get("url") == url or (n.get("children") and contains(n["children"]))
            for n in nodes
        )

    assert contains(tree), "the new bookmark is not in the live tree"

    journal_dir = live["data"] / "journal"

    def created_record():
        for path in journal_dir.glob("*.jsonl"):
            for line in path.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                if record.get("event") == "onCreated" and record.get("id") == node_id:
                    return record
        return None

    assert wait_for(created_record, 20, "the create to be journalled")


def test_create_without_a_url_is_an_error_not_a_silent_no_op(live):
    reply = post_cmd(live["port"], live["token"], "bookmarks.create", {"title": "no url"},
                     timeout=30)
    assert "error" in reply
    assert "url" in reply["error"]


def test_remove_deletes_the_node_and_journals_it(live):
    url = "https://remove-probe.test/one"
    created = post_cmd(live["port"], live["token"], "bookmarks.create",
                       {"title": "remove probe", "url": url})["result"]["created"]

    reply = post_cmd(live["port"], live["token"], "bookmarks.remove",
                     {"id": created["id"], "expectUrl": url})
    assert "error" not in reply, reply
    assert reply["result"]["removed"]["url"] == url

    tree = post_cmd(live["port"], live["token"], "bookmarks.tree")["result"]["tree"]

    def contains(nodes):
        return any(n.get("url") == url or (n.get("children") and contains(n["children"]))
                   for n in nodes)

    assert not contains(tree), "the bookmark is still in the tree after remove"

    journal_dir = live["data"] / "journal"

    def removed_record():
        for path in journal_dir.glob("*.jsonl"):
            for line in path.read_text(encoding="utf-8").splitlines():
                r = json.loads(line)
                if r.get("event") == "onRemoved" and r.get("id") == created["id"]:
                    return r
        return None

    assert wait_for(removed_record, 20, "the remove to be journalled")


def test_remove_refuses_when_the_url_does_not_match_the_id(live):
    """The guard that makes remove safe: ids are small reused integers, so a stale one must
    not be able to delete an unrelated bookmark."""
    url = "https://remove-probe.test/keepme"
    created = post_cmd(live["port"], live["token"], "bookmarks.create",
                       {"title": "keep me", "url": url})["result"]["created"]

    reply = post_cmd(live["port"], live["token"], "bookmarks.remove",
                     {"id": created["id"], "expectUrl": "https://something-else.test/"},
                     timeout=30)
    assert "error" in reply
    assert "refusing" in reply["error"]

    tree = post_cmd(live["port"], live["token"], "bookmarks.tree")["result"]["tree"]

    def contains(nodes):
        return any(n.get("url") == url or (n.get("children") and contains(n["children"]))
                   for n in nodes)

    assert contains(tree), "refused remove must leave the bookmark untouched"


def test_remove_refuses_a_folder(live):
    """'1' is the bookmarks bar. Deleting a folder is a different intent, and removeTree
    would take its whole contents."""
    reply = post_cmd(live["port"], live["token"], "bookmarks.remove",
                     {"id": "1", "expectUrl": "whatever"}, timeout=30)
    assert "error" in reply
    assert "folder" in reply["error"]


def test_remove_needs_an_expected_url(live):
    reply = post_cmd(live["port"], live["token"], "bookmarks.remove",
                     {"id": "1"}, timeout=30)
    assert "error" in reply
    assert "expectUrl" in reply["error"]


def test_update_changes_title_and_url_and_reports_the_old_values(live):
    old_url = "https://update-probe.test/before"
    new_url = "https://update-probe.test/after"
    created = post_cmd(live["port"], live["token"], "bookmarks.create",
                       {"title": "before", "url": old_url})["result"]["created"]

    reply = post_cmd(live["port"], live["token"], "bookmarks.update",
                     {"id": created["id"], "expectUrl": old_url,
                      "title": "after", "url": new_url})
    assert "error" not in reply, reply
    # The old values must come back: onChanged reports only the new ones, so this reply is
    # the only record of what was overwritten.
    assert reply["result"]["before"] == {"id": created["id"], "title": "before",
                                        "url": old_url}
    assert reply["result"]["after"]["title"] == "after"
    assert reply["result"]["after"]["url"] == new_url

    tree = post_cmd(live["port"], live["token"], "bookmarks.tree")["result"]["tree"]

    def urls(nodes, out):
        for n in nodes:
            if n.get("url"):
                out.append(n["url"])
            if n.get("children"):
                urls(n["children"], out)
        return out

    live_urls = urls(tree, [])
    assert new_url in live_urls and old_url not in live_urls


def test_update_can_change_only_the_title(live):
    url = "https://update-probe.test/title-only"
    created = post_cmd(live["port"], live["token"], "bookmarks.create",
                       {"title": "old title", "url": url})["result"]["created"]

    reply = post_cmd(live["port"], live["token"], "bookmarks.update",
                     {"id": created["id"], "expectUrl": url, "title": "new title"})
    assert reply["result"]["after"]["title"] == "new title"
    assert reply["result"]["after"]["url"] == url, "url must be untouched"


def test_update_is_journalled_as_onchanged(live):
    url = "https://update-probe.test/journal"
    created = post_cmd(live["port"], live["token"], "bookmarks.create",
                       {"title": "j-before", "url": url})["result"]["created"]
    post_cmd(live["port"], live["token"], "bookmarks.update",
             {"id": created["id"], "expectUrl": url, "title": "j-after"})

    journal_dir = live["data"] / "journal"

    def changed_record():
        for path in journal_dir.glob("*.jsonl"):
            for line in path.read_text(encoding="utf-8").splitlines():
                r = json.loads(line)
                if r.get("event") == "onChanged" and r.get("id") == created["id"]:
                    return r
        return None

    record = wait_for(changed_record, 20, "the update to be journalled")
    assert record["node"].get("title") == "j-after"


def test_update_refuses_when_the_url_does_not_match(live):
    url = "https://update-probe.test/guarded"
    created = post_cmd(live["port"], live["token"], "bookmarks.create",
                       {"title": "guarded", "url": url})["result"]["created"]

    reply = post_cmd(live["port"], live["token"], "bookmarks.update",
                     {"id": created["id"], "expectUrl": "https://wrong.test/",
                      "title": "should not apply"}, timeout=30)
    assert "error" in reply and "refusing" in reply["error"]

    tree = post_cmd(live["port"], live["token"], "bookmarks.tree")["result"]["tree"]

    def titled(nodes):
        return any(n.get("title") == "guarded" or (n.get("children") and titled(n["children"]))
                   for n in nodes)

    assert titled(tree), "a refused update must leave the bookmark untouched"


def test_update_needs_something_to_change(live):
    url = "https://update-probe.test/nochange"
    created = post_cmd(live["port"], live["token"], "bookmarks.create",
                       {"title": "nochange", "url": url})["result"]["created"]

    reply = post_cmd(live["port"], live["token"], "bookmarks.update",
                     {"id": created["id"], "expectUrl": url}, timeout=30)
    assert "error" in reply and "title and/or url" in reply["error"]


def test_update_refuses_a_folder(live):
    reply = post_cmd(live["port"], live["token"], "bookmarks.update",
                     {"id": "1", "expectUrl": "whatever", "title": "renamed"}, timeout=30)
    assert "error" in reply and "folder" in reply["error"]


def test_bridge_commands_lists_what_is_actually_loaded(live):
    reply = post_cmd(live["port"], live["token"], "bridge.commands")
    names = reply["result"]["commands"]
    # Every command the extension actually exposes today. Kept exhaustive on purpose: this
    # is the one test that fails if a command is added or removed without anyone noticing,
    # and it doubles as the list a reader can trust.
    assert names == [
        "bookmarks.count",
        "bookmarks.create",
        "bookmarks.remove",
        "bookmarks.tree",
        "bookmarks.update",
        "bridge.commands",
    ]


def test_a_self_reload_would_leave_the_worker_dormant(live):
    """Pins the finding that keeps `bridge.reload` unimplemented (see features/bridge.js).

    chrome.runtime.reload() fires, but the reloaded extension does not restart its service
    worker and chrome.alarms are cleared, so nothing revives it. If a future Chrome changes
    this, THIS TEST STARTS FAILING — which is the signal that a self-reload command becomes
    viable and the manual click can go away.
    """
    session = sw_session(live["cdp"], live["ext_id"])

    def sw_target_id():
        return next(
            (t["targetId"] for t in live["cdp"].targets()
             if t["type"] == "service_worker" and live["ext_id"] in t["url"]),
            None,
        )

    before = sw_target_id()
    assert before, "no service worker running before the reload"

    live["cdp"].call(
        "Runtime.evaluate",
        {"expression": "setTimeout(() => chrome.runtime.reload(), 100)"},
        session_id=session,
    )

    # The worker must actually go away — otherwise this test proves nothing.
    wait_for(lambda: sw_target_id() is None, 30, "the worker to disappear on reload")

    # And it must STAY away. 15s is well past the 30s alarm period being useful, and past
    # any plausible automatic restart.
    time.sleep(15)
    assert sw_target_id() is None, (
        "the worker came back on its own after a self-reload — Chrome's behaviour changed, "
        "so bridge.reload is now viable; see modules/chrome-bridge/extension/features/bridge.js"
    )
