import io
import json
import threading
from http.client import HTTPConnection

import pytest

from agent_inbox import artifacts, serve, store
from agent_inbox.cli import main
from agent_inbox.constants import EXIT_OK, EXIT_USAGE
from agent_inbox.errors import ValidationError
from agent_inbox.frame import make_server
from agent_inbox.validate import validate_request, validate_update
from limits import PATIENCE

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
MP4 = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 4
MP3 = b"ID3\x04\x00" + b"\x01" * 200


def media(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    return path


def fetch(path, headers=None):
    server = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    try:
        client = HTTPConnection(host, port, timeout=PATIENCE)
        client.request("GET", path, headers=headers or {})
        resp = client.getresponse()
        return resp.status, dict(resp.getheaders()), resp.read()
    finally:
        server.shutdown()
        server.server_close()


def post(conn, html, files):
    return store.create_entry(
        conn, "post", validate_request({"title": "report", "html": html}, "post"), script="ana", files=files,
    )


def test_image_video_and_audio_show_on_the_page(conn, tmp_path):
    files = artifacts.to_items(
        [str(media(tmp_path, "shot.png", PNG)), f"clip.mp4={media(tmp_path, 'rec.mp4', MP4)}",
         str(media(tmp_path, "voice.mp3", MP3))],
        None,
    )
    html = '<img src="artifact:shot.png"> {{artifact:clip.mp4}} {{ artifact:voice.mp3 }} {{artifact:nope.png}}'
    e = post(conn, html, files)
    listed = {a["name"]: a for a in store.get_entry(conn, e["id"])["artifacts"]}
    assert {n: a["kind"] for n, a in listed.items()} == {"shot.png": "image", "clip.mp4": "video", "voice.mp3": "audio"}
    assert "data" not in listed["shot.png"]
    status, _, body = fetch(f"/h/{e['id']}")
    page = body.decode()
    assert status == 200
    assert f'<img src="/h/{e["id"]}/a/shot.png?h={listed["shot.png"]["sha256"][:12]}">' in page
    assert f'<video src="/h/{e["id"]}/a/clip.mp4?h=' in page and "controls playsinline" in page
    assert f'<audio src="/h/{e["id"]}/a/voice.mp3?h=' in page
    assert "[missing artifact: nope.png]" in page
    assert "artifact:" not in page.replace("[missing artifact:", "")


def test_with_no_html_page_the_frame_shows_every_player(conn, tmp_path):
    shot = [str(media(tmp_path, "shot.png", PNG))]
    embeds = ["demo=https://youtu.be/dQw4w9WgXcQ", "named=https://vimeo.com/76979871"]
    e = store.create_entry(
        conn, "post", validate_request({"title": "report", "summary": "Watch artifact:named first."}, "post"),
        script="ana", files=artifacts.to_items(shot, embeds),
    )
    assert store.current_html(store.get_entry(conn, e["id"])) is None
    page = fetch(f"/h/{e['id']}")[2].decode()
    # The entry page draws the picture. The text can only link a player, so naming one does not hide it.
    assert "youtube-nocookie.com/embed/dQw4w9WgXcQ" in page and "player.vimeo.com/video/76979871" in page
    assert "/a/shot.png" not in page


def test_unplaced_reads_the_text_as_the_page_renders_it():
    items = [{"name": n, "kind": "text" if n.endswith(".md") else "image"} for n in (
        "a.png", "b_c-1.md", "c.md", "code.md", "code.png", "in-link.md", "table.md", "table.png", "reply.md", "html.png",
        "holder.png", "script.png", "none.md")]
    entry = {
        "summary": "![A](artifact:a.png) and *artifact:b_c-1.md*",
        "digest": "| Shot |\n|---|\n| {{ artifact:table.md }} ![T](artifact:table.png) |",
        "context": "`artifact:code.md`\n\n    ![](artifact:code.png)", "detail": "[C](artifact:c.md), [artifact:in-link.md](https://x.test/)",
        "thread": [{"type": "reply", "text": "see artifact:reply.md"}, {"type": "followup", "text": "and artifact:none.md?"}],
    }
    page = '<img data-src=\'artifact:html.png\'>{{artifact:holder.png}}<script>play("artifact:script.png")</script>'
    names = [item["name"] for item in artifacts.unplaced(entry, items, page)]
    assert names == ["code.md", "code.png", "in-link.md", "script.png", "none.md"]
    assert artifacts.unplaced({}, items) == items


@pytest.mark.parametrize("kind", ["image", "video", "audio"])
def test_a_link_to_a_picture_clip_or_sound_does_not_place_it(kind):
    # The report av-i1724 named its two screenshots as {{artifact:now}} in its detail: a link, and nothing showed them.
    items = [{"name": n, "kind": kind} for n in ("drawn", "linked", "holder", "named", "reply", "in-html")]
    entry = {
        "digest": "![D](artifact:drawn) [L](artifact:linked)", "detail": "**Now**\n\n{{artifact:holder}}\n\nartifact:named",
        "thread": [{"type": "reply", "text": "see artifact:reply"}],
    }
    names = [item["name"] for item in artifacts.unplaced(entry, items, "{{artifact:in-html}}")]
    assert names == ["linked", "holder", "named", "reply"]


def test_only_a_page_places_a_hosted_player():
    items = [{"name": n, "kind": "embed"} for n in ("drawn", "linked", "in-html", "loose")]
    entry = {"digest": "![D](artifact:drawn) [L](artifact:linked)"}
    assert artifacts.unplaced(entry, items) == items
    # With a page, the frame is the page: a player it leaves out is a link, in the text or on its own.
    assert [item["name"] for item in artifacts.unplaced(entry, items, "{{artifact:in-html}}")] == ["loose"]


def test_file_is_served_after_the_source_is_gone(conn, tmp_path):
    path = media(tmp_path, "clip.mp4", MP4)
    e = post(conn, "{{artifact:clip.mp4}}", artifacts.to_items([str(path)], None))
    path.unlink()
    status, headers, body = fetch(f"/h/{e['id']}/a/clip.mp4")
    assert status == 200 and body == MP4
    assert headers["Content-Type"] == "video/mp4"
    assert headers["Accept-Ranges"] == "bytes"
    assert headers["X-Content-Type-Options"] == "nosniff"


def test_video_range_requests(conn, tmp_path):
    e = post(conn, "", artifacts.to_items([str(media(tmp_path, "clip.mp4", MP4))], None))
    status, headers, body = fetch(f"/h/{e['id']}/a/clip.mp4", {"Range": "bytes=0-1"})
    assert status == 206 and body == MP4[:2]
    assert headers["Content-Range"] == f"bytes 0-1/{len(MP4)}"
    status, _, body = fetch(f"/h/{e['id']}/a/clip.mp4", {"Range": "bytes=100-"})
    assert status == 206 and body == MP4[100:]
    status, _, body = fetch(f"/h/{e['id']}/a/clip.mp4", {"Range": "bytes=-10"})
    assert status == 206 and body == MP4[-10:]
    assert fetch(f"/h/{e['id']}/a/clip.mp4", {"Range": f"bytes={len(MP4)}-"})[0] == 416
    etag = headers["ETag"]
    assert fetch(f"/h/{e['id']}/a/clip.mp4", {"If-None-Match": etag})[0] == 304


@pytest.mark.parametrize("url,vid", [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10", "dQw4w9WgXcQ"),
    ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
])
def test_youtube_links_become_a_player(url, vid):
    embed = artifacts.embed_for(url)
    assert embed["player"] == f"https://www.youtube-nocookie.com/embed/{vid}"
    assert embed["link"] == f"https://www.youtube.com/watch?v={vid}"


def test_vimeo_link_becomes_a_player():
    assert artifacts.embed_for("https://vimeo.com/76979871")["player"] == "https://player.vimeo.com/video/76979871"


@pytest.mark.parametrize("url", [
    "javascript:alert(1)",
    "https://evil.example/embed/dQw4w9WgXcQ",
    "https://www.youtube.com/watch?v=\"><script>",
    "file:///etc/passwd",
])
def test_other_embed_urls_are_refused(url):
    with pytest.raises(ValidationError):
        artifacts.embed_for(url)


def test_embed_renders_a_safe_player_in_the_frame(conn):
    e = post(conn, "<p>demo</p>{{artifact:demo}}", artifacts.to_items(None, ["demo=https://youtu.be/dQw4w9WgXcQ"]))
    page = fetch(f"/h/{e['id']}")[2].decode()
    assert '<iframe src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ" title="demo"' in page
    assert 'referrerpolicy="strict-origin-when-cross-origin"' in page
    assert '<a href="https://www.youtube.com/watch?v=dQw4w9WgXcQ" rel="noopener">Open demo on YouTube</a>' in page
    # An embed has no bytes to serve.
    assert fetch(f"/h/{e['id']}/a/demo")[0] == 404


def test_embed_needs_a_name():
    with pytest.raises(ValidationError, match="NAME=URL"):
        artifacts.read_embed("https://youtu.be/dQw4w9WgXcQ")


def test_oversize_file_is_refused_with_the_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(artifacts, "ARTIFACT_MAX_BYTES", 100)
    with pytest.raises(ValidationError, match=rf"clip.mp4 is {len(MP4)} bytes, over the 100 bytes limit"):
        artifacts.read_file(str(media(tmp_path, "clip.mp4", MP4)))


def test_entry_total_is_limited(conn, monkeypatch, tmp_path):
    monkeypatch.setattr(artifacts, "ENTRY_ARTIFACTS_MAX_BYTES", len(MP4) + 10)
    files = artifacts.to_items([str(media(tmp_path, "a.mp4", MP4)), str(media(tmp_path, "b.mp4", MP4))], None)
    before = conn.execute("SELECT count(*) AS n FROM entries").fetchone()["n"]
    with pytest.raises(ValidationError, match="limit per entry"):
        post(conn, "", files)
    # The refused batch leaves no entry and no artifact behind.
    assert conn.execute("SELECT count(*) AS n FROM entries").fetchone()["n"] == before
    assert conn.execute("SELECT count(*) AS n FROM artifacts").fetchone()["n"] == 0


@pytest.mark.parametrize("name,data,message", [
    (".env", b"SECRET=1", "must be letters"),
    ("page.html", b"<p>hi</p>", "not an allowed type"),
    ("logo.svg", b"<svg onload=alert(1)>", "not an allowed type"),
    ("id_rsa", b"-----BEGIN", "not an allowed type"),
    ("fake.png", b"SECRET=1\n" * 4, "does not look like image/png"),
    ("binary.txt", b"hello\x00world", "does not look like UTF-8 text"),
    ("badutf8.md", b"\xff\xfe\xfd", "does not look like UTF-8 text"),
])
def test_disallowed_files_are_refused(tmp_path, name, data, message):
    with pytest.raises(ValidationError, match=message):
        artifacts.read_file(str(media(tmp_path, name, data)))


def test_missing_path_is_refused(tmp_path):
    with pytest.raises(ValidationError, match="is not a file"):
        artifacts.read_file(str(tmp_path / "gone.png"))
    with pytest.raises(ValidationError, match="is not a file"):
        artifacts.read_file(str(tmp_path))


def test_cli_reports_limits_and_creates_nothing(inbox_db, conn, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"title": "t"})))
    assert main(["post", "--script", "ana", "--attach", str(media(tmp_path, "logo.svg", b"<svg/>"))]) == EXIT_USAGE
    err = capsys.readouterr().err
    assert "logo.svg is not an allowed type" in err
    assert conn.execute("SELECT count(*) AS n FROM entries").fetchone()["n"] == 0


def test_cli_attaches_and_embeds(inbox_db, monkeypatch, capsys, tmp_path):
    shot = media(tmp_path, "shot.png", PNG)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"title": "t", "html": "{{artifact:shot.png}}"})))
    assert main([
        "post", "--script", "ana", "--attach", str(shot), "--embed", "demo=https://youtu.be/dQw4w9WgXcQ",
    ]) == EXIT_OK
    eid = json.loads(capsys.readouterr().out)["entry"]
    assert main(["get", eid]) == EXIT_OK
    got = json.loads(capsys.readouterr().out)
    assert sorted(a["name"] for a in got["artifacts"]) == ["demo", "shot.png"]


def ask(conn, html):
    e = store.create_entry(
        conn, "ask", validate_request({"title": "t", "html": html, "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    conn.commit()
    return e


class _OpenPipe(io.StringIO):
    """A stdin a harness left open: reading it would wait forever."""

    def isatty(self):
        return False

    def read(self, *args):
        raise AssertionError("stdin was read")


def test_cli_update_with_artifacts_does_not_read_stdin(inbox_db, conn, monkeypatch, capsys, tmp_path):
    e = ask(conn, "{{artifact:shot.png}}")
    monkeypatch.setattr("sys.stdin", _OpenPipe())
    assert main(["update", e["id"], "--attach", str(media(tmp_path, "shot.png", PNG))]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["artifacts"] == ["shot.png"]


def test_cli_update_with_artifacts_takes_fields_from_file(inbox_db, conn, monkeypatch, capsys, tmp_path):
    e = ask(conn, "old")
    req = tmp_path / "req.json"
    req.write_text(json.dumps({"summary": "now with a shot"}))
    monkeypatch.setattr("sys.stdin", _OpenPipe())
    assert main(["update", e["id"], "--file", str(req), "--attach", str(media(tmp_path, "shot.png", PNG))]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["fields"] == ["summary"]


def test_request_json_cannot_name_a_path(conn, tmp_path):
    secret = media(tmp_path, "shot.png", PNG)
    req = validate_request(
        {"title": "t", "html": "<p>x</p>", "attach": [str(secret)], "artifacts": [str(secret)]}, "post",
    )
    e = store.create_entry(conn, "post", req, script="ana")
    assert store.get_entry(conn, e["id"])["artifacts"] == []


@pytest.mark.parametrize("tail", [
    "..%2F..%2F..%2Fetc%2Fpasswd",
    "%2Fetc%2Fpasswd",
    "..",
    "shot.png%00",
    "other.png",
])
def test_artifact_urls_only_reach_stored_artifacts(conn, tmp_path, tail):
    media(tmp_path, "other.png", PNG)  # on disk, never attached
    e = post(conn, "", artifacts.to_items([str(media(tmp_path, "shot.png", PNG))], None))
    assert fetch(f"/h/{e['id']}/a/{tail}")[0] == 404
    assert fetch(f"/h/{e['id']}/a/../../etc/passwd")[0] == 404
    assert fetch(f"/h/ib-none/a/shot.png")[0] == 404


def test_update_with_artifacts_only_is_a_new_page(conn, tmp_path):
    e = store.create_entry(
        conn, "ask", validate_request({"title": "t", "html": "{{artifact:shot.png}}", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    assert "[missing artifact: shot.png]" in fetch(f"/h/{e['id']}")[2].decode()
    result = store.update_entry(conn, e["id"], {}, files=artifacts.to_items([str(media(tmp_path, "shot.png", PNG))], None))
    assert result["artifacts"] == ["shot.png"] and result["fields"] == []
    entry = store.get_entry(conn, e["id"])
    assert entry["html_version"] == result["seq"]
    assert f'<img src="/h/{e["id"]}/a/shot.png' in fetch(f"/h/{e['id']}")[2].decode()


def test_artifact_only_reply_keeps_the_reply_page(conn, tmp_path):
    e = post(conn, "ORIGINAL", None)
    store.add_reply(conn, e["id"], "v2", html="REPLY PAGE {{artifact:shot.png}}")
    more = store.add_reply(conn, e["id"], "more", files=artifacts.to_items([str(media(tmp_path, "shot.png", PNG))], None))
    entry = store.get_entry(conn, e["id"])
    assert entry["html_version"] == more["seq"]
    assert store.current_html(entry).startswith("REPLY PAGE")
    assert f'REPLY PAGE <figure class="inbox-figure"><a href="/h/{e["id"]}/a/shot.png' in fetch(f"/h/{e['id']}")[2].decode()


def test_artifact_only_update_keeps_the_reply_page(conn, tmp_path):
    e = store.create_entry(
        conn, "ask", validate_request({"title": "t", "html": "ORIGINAL", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    store.add_reply(conn, e["id"], "v2", html="REPLY PAGE")
    result = store.update_entry(conn, e["id"], {}, files=artifacts.to_items([str(media(tmp_path, "shot.png", PNG))], None))
    entry = store.get_entry(conn, e["id"])
    assert entry["html_version"] == result["seq"]
    assert store.current_html(entry) == "REPLY PAGE"


def test_update_with_html_after_a_reply_page_wins(conn):
    e = store.create_entry(
        conn, "ask", validate_request({"title": "t", "html": "ORIGINAL", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1",
    )
    store.add_reply(conn, e["id"], "v2", html="REPLY PAGE")
    store.update_entry(conn, e["id"], validate_update({"html": "UPDATED"}))
    assert store.current_html(store.get_entry(conn, e["id"])) == "UPDATED"


def test_update_needs_text_or_artifacts(conn):
    e = store.create_entry(
        conn, "ask", validate_request({"title": "t", "control": CHOICE}, "ask"), engine="claude", session_id="s-1",
    )
    with pytest.raises(ValidationError, match="update needs"):
        store.update_entry(conn, e["id"], {})


def test_reply_can_carry_artifacts_and_replace_one(conn, tmp_path):
    first = media(tmp_path, "shot.png", PNG)
    e = post(conn, "{{artifact:shot.png}}", artifacts.to_items([str(first)], None))
    old_sha = store.get_entry(conn, e["id"])["artifacts"][0]["sha256"]
    newer = media(tmp_path, "v2.png", PNG + b"v2")
    reply = store.add_reply(
        conn, e["id"], "new shot", html="v2 {{artifact:shot.png}}", files=artifacts.to_items([f"shot.png={newer}"], None),
    )
    entry = store.get_entry(conn, e["id"])
    assert entry["html_version"] == reply["seq"]
    assert len(entry["artifacts"]) == 1 and entry["artifacts"][0]["sha256"] != old_sha
    assert fetch(f"/h/{e['id']}/a/shot.png")[2] == PNG + b"v2"


def test_old_closed_artifacts_are_purged(conn, tmp_path):
    old = post(conn, "", artifacts.to_items([str(media(tmp_path, "shot.png", PNG))], None))
    store.archive(conn, old["id"])
    conn.execute("UPDATE entries SET updated_at = now() - interval '91 days' WHERE id = %s", (old["id"],))
    assert artifacts.purge(conn) == 1
    assert store.get_entry(conn, old["id"])["artifacts"] == []
    assert fetch(f"/h/{old['id']}/a/shot.png")[0] == 404


def test_fresh_and_open_artifacts_stay(conn, tmp_path):
    shot = str(media(tmp_path, "shot.png", PNG))
    fresh = post(conn, "", artifacts.to_items([shot], None))
    store.archive(conn, fresh["id"])
    open_q = store.create_entry(
        conn, "ask", validate_request({"title": "t", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-1", files=artifacts.to_items([shot], None),
    )
    conn.execute("UPDATE entries SET updated_at = now() - interval '91 days' WHERE id = %s", (open_q["id"],))
    assert artifacts.purge(conn) == 0
    assert len(store.get_entry(conn, fresh["id"])["artifacts"]) == 1
    assert len(store.get_entry(conn, open_q["id"])["artifacts"]) == 1


def test_sweep_purges_artifacts(conn, tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(artifacts, "purge", lambda c: called.append(c) or 0)
    monkeypatch.setattr("agent_inbox.notify.push_pending", lambda c: None)
    monkeypatch.setattr("agent_inbox.notify.push_answerable", lambda c, freed: None)
    serve.sweep(conn)
    assert called


def test_text_artifacts_store_and_preview_bounded(conn, tmp_path, monkeypatch):
    note = media(tmp_path, "notes.md", "# Plan\n\nCafé <script>alert(1)</script>\n".encode("utf-8"))
    diff = media(tmp_path, "fix.diff", b"+line\n-old\n")
    files = artifacts.to_items([str(note), str(diff)], None)
    e = post(conn, '<a href="artifact:notes.md">plan</a> {{artifact:fix.diff}}', files)
    note.unlink()
    listed = {a["name"]: a for a in store.get_entry(conn, e["id"])["artifacts"]}
    assert listed["notes.md"]["kind"] == "text"
    assert listed["fix.diff"]["kind"] == "text"
    text, size, truncated = artifacts.read_text_preview(conn, e["id"], "notes.md")
    assert not truncated and size == len(text.encode("utf-8"))
    assert "<script>alert(1)</script>" in text

    # Truncation at a multi-byte boundary drops the partial trailing codepoint cleanly.
    prefix, full_size, trunc = artifacts.read_text_preview(conn, e["id"], "notes.md", max_bytes=12)
    assert trunc is True and full_size == size and prefix == "# Plan\n\nCaf"
    assert artifacts.read_text_preview(conn, e["id"], "missing.md") is None

    # Text limit can be tighter than media limit.
    monkeypatch.setattr(artifacts, "TEXT_MAX_BYTES", 5)
    with pytest.raises(ValidationError, match="keep text files concise"):
        artifacts.read_file(str(diff))

    # Frame rendering marks text artifacts for the parent viewer bridge.
    page = fetch(f"/h/{e['id']}")[2].decode()
    assert f'<a href="/h/{e["id"]}/a/notes.md?h=' in page and 'data-artifact="notes.md"' in page
    assert '<button type="button" class="inbox-artifact" data-artifact="fix.diff">fix.diff</button>' in page


def test_db_migration_widens_artifacts_kind_check_for_text(inbox_db):
    import psycopg
    from agent_inbox import db
    raw = psycopg.connect(inbox_db, autocommit=True)
    try:
        raw.execute(db.schema_sql())
        raw.execute(
            """
            CREATE TABLE artifacts (
                entry_id   text NOT NULL REFERENCES entries (id) ON DELETE CASCADE,
                name       text NOT NULL,
                kind       text NOT NULL CHECK (kind IN ('image', 'video', 'audio', 'embed')),
                mime       text,
                size       bigint NOT NULL DEFAULT 0,
                sha256     text,
                data       bytea,
                embed      jsonb,
                created_at timestamptz NOT NULL DEFAULT now(),
                PRIMARY KEY (entry_id, name)
            )
            """
        )
    finally:
        raw.close()
    with db.connect() as conn:
        assert conn.execute(
            "SELECT 1 FROM pg_constraint WHERE conrelid = 'artifacts'::regclass "
            "AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%text%'"
        ).fetchone() is not None


def test_an_image_is_a_captioned_card_that_opens_full_size(conn, tmp_path):
    files = artifacts.to_items(
        [str(media(tmp_path, "shot.png", PNG)), str(media(tmp_path, "clip.mp4", MP4))], None,
    )
    e = post(conn, "{{artifact:shot.png}} {{artifact:clip.mp4}}", files)
    page = fetch(f"/h/{e['id']}")[2].decode()
    url = f"/h/{e['id']}/a/shot.png?h="
    # A card with its name: a border, a caption, and the link that opens the file.
    assert f'<figure class="inbox-figure"><a href="{url}' in page
    assert 'data-image="shot.png" title="Open shot.png full size"><img src="' in page
    assert f"<figcaption><b>shot.png</b><span>{len(PNG)} bytes</span></figcaption>" in page
    assert "<figcaption><b>clip.mp4</b>" in page and page.count('<figure class="inbox-figure">') == 2
    assert ".inbox-figure {" in page and "border: 1px solid" in page and "prefers-color-scheme: dark" in page
    # The frame hands an image click to the entry page, except when it is the whole tab.
    assert 'parent.postMessage({ inbox: "image"' in page and "parent === window" in page


def test_the_height_script_starts_once_the_body_exists(conn, tmp_path):
    e = post(conn, "<p>last</p>", None)
    page = fetch(f"/h/{e['id']}")[2].decode()
    # After the agent's page, and it waits for the body: run from the head, observe(document.body) threw.
    assert page.index("<p>last</p>") < page.index("new ResizeObserver(report).observe(document.body)")
    assert 'if (document.body) start();\n  else addEventListener("DOMContentLoaded", start);' in page
    assert 'addEventListener("resize", report)' in page
    assert 'e.data.inbox === "measure"' in page
