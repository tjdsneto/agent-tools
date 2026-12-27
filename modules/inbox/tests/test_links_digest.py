"""links, digest and "picture": "asked" on an inbox entry (agent-tools 0181).

A question shows the pages to open and the material its options act on above the answer, never
folded; a question about what its picture shows lifts the picture above the answer too; and
`![caption](artifact:name)` draws an attached picture, clip or sound where the text names it."""
import io
import json
import re
import threading
from http.client import HTTPConnection

import pytest

from agent_inbox import artifacts, db, frame, improve, notify, store
from agent_inbox.cli import main
from agent_inbox.constants import EXIT_OK, EXIT_USAGE
from agent_inbox.errors import ValidationError
from agent_inbox.notify import card
from agent_inbox.validate import validate_request, validate_update
from agent_inbox.web import make_server

CHOICE = {"type": "choice", "options": [
    {"id": "publish", "label": "Publish the findings as drafted", "recommended": True},
    {"id": "vote", "label": "Vote the pairs first"},
]}
ASKER = ["--engine", "claude", "--session-id", "s-1"]
LINKS = [
    {"label": "Vote the 20 pairs", "url": "https://videos.home/compare?test=0465", "note": "the 20 pairs of this test, blind"},
    {"label": "Watch the films", "url": "https://videos.home/films/0465"},
]
DIGEST = "## Findings to publish\n\n| Pair | Winner |\n|---|---|\n| 1 | bang |\n\nThe bang motion wins 14 of 20 pairs."
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
MP4 = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 4


def _stdin(monkeypatch, payload):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))


def _out(capsys):
    return json.loads(capsys.readouterr().out)


@pytest.fixture
def http(conn):
    server = make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address
    server.shutdown()
    server.server_close()


def _page(http, entry_id: str) -> str:
    client = HTTPConnection(http[0], http[1], timeout=5)
    client.request("GET", f"/e/{entry_id}")
    resp = client.getresponse()
    assert resp.status == 200
    return resp.read().decode()


def _folded(body: str, at: int) -> bool:
    """Whether position `at` sits inside a <details> element."""
    before = body[:at]
    return before.count("<details") > before.count("</details>")


def _at(body: str, marker: str) -> int:
    at = body.find(marker)
    assert at >= 0, f"{marker!r} not on the page"
    return at


def _ask(conn, **fields):
    return store.create_entry(
        conn, "ask", validate_request({"title": "Publish the bang-motion findings?", "control": CHOICE, **fields}, "ask"),
        engine="claude", session_id="s-1",
    )


# E-1 (R-1, R-2)

def test_ask_stores_links_and_digest_and_get_returns_them(inbox_db, monkeypatch, capsys):
    _stdin(monkeypatch, {"title": "Publish the findings?", "control": CHOICE, "links": LINKS, "digest": DIGEST})
    assert main(["ask", *ASKER]) == EXIT_OK
    eid = _out(capsys)["entry"]
    assert main(["get", eid]) == EXIT_OK
    got = _out(capsys)
    assert got["links"] == LINKS
    assert got["digest"] == DIGEST


@pytest.mark.parametrize("links, reason", [
    ([{"label": "Vote", "url": "javascript:alert(1)"}], "links[0].url must be an HTTP(S) URL"),
    ([{"label": f"Link {n}", "url": f"https://x.test/{n}"} for n in range(7)], "links has 7 items, over the 6 limit"),
    ([{"label": "x" * 61, "url": "https://x.test/"}], "links[0].label is 61 characters, over the 60 limit"),
])
def test_bad_links_are_refused_naming_the_field(inbox_db, monkeypatch, capsys, links, reason):
    _stdin(monkeypatch, {"title": "Publish the findings?", "control": CHOICE, "links": links})
    assert main(["ask", *ASKER]) == EXIT_USAGE
    assert reason in capsys.readouterr().err
    with db.connect() as conn:
        assert store.list_entries(conn) == []


@pytest.mark.parametrize("links, reason", [
    ("https://x.test/", "links must be a list"),
    ([{"url": "https://x.test/"}], "links[0].label must be text"),
    ([{"label": "Two\nlines", "url": "https://x.test/"}], "links[0].label must be one line"),
    ([{"label": "Vote", "url": "https://x.test/", "note": "n" * 121}], "links[0].note is 121 characters, over the 120 limit"),
    ([{"label": "Vote", "url": "https://x.test/", "href": "y"}], "links[0] takes only label, url and note"),
    ([{"label": "Vote", "url": "ftp://x.test/"}], "links[0].url must be an HTTP(S) URL"),
    ([{"label": "Vote", "url": "https://"}], "links[0].url must be an HTTP(S) URL"),
])
def test_link_shapes(links, reason):
    with pytest.raises(ValidationError, match=re.escape(reason)):
        validate_request({"title": "T?", "control": CHOICE, "links": links}, "ask")


def test_empty_links_and_digest_are_absent():
    req = validate_request({"title": "T?", "control": CHOICE, "links": [], "digest": "  \n"}, "ask")
    assert req["links"] is None and req["digest"] is None
    with pytest.raises(ValidationError, match="digest must be text"):
        validate_request({"title": "T?", "control": CHOICE, "digest": ["x"]}, "ask")


def test_picture_is_asked_or_absent_and_only_on_a_question():
    assert validate_request({"title": "T?", "control": CHOICE, "picture": "asked"}, "ask")["picture"] == "asked"
    assert "picture" not in validate_request({"title": "T?", "control": CHOICE}, "ask")
    with pytest.raises(ValidationError, match='picture must be "asked"'):
        validate_request({"title": "T?", "control": CHOICE, "picture": "above"}, "ask")
    with pytest.raises(ValidationError, match='only a question takes "picture"'):
        validate_request({"title": "Report", "picture": "asked"}, "post")


def test_a_post_carries_links_and_digest():
    req = validate_request({"title": "Report", "links": LINKS, "digest": DIGEST}, "post")
    assert req["links"] == LINKS and req["digest"] == DIGEST


# R-3 order, on a plain page (the browser test checks it at 390 and 1280 px)

def test_open_question_shows_links_and_digest_above_the_answer_unfolded(conn, http):
    entry = _ask(conn, summary="Publish or vote first.", links=LINKS, digest=DIGEST,
                 context="The test ran on 2026-12-22.", detail="Long reference. " * 80, html="<p>chart</p>")
    body = _page(http, entry["id"])
    order = [
        _at(body, '<h1 class="title">'), _at(body, 'class="links"'), _at(body, 'class="md sum"'),
        _at(body, 'class="md digest"'), _at(body, "Remember the context"), _at(body, '<legend>Your answer</legend>'),
        _at(body, '<details class="bg"'),
    ]
    assert order == sorted(order), order
    assert not _folded(body, _at(body, 'class="links"')) and not _folded(body, _at(body, 'class="md digest"'))
    nav = re.search(r'<nav class="links"[\s\S]*?</nav>', body).group(0)
    assert nav.count("<a ") == 2
    assert 'href="https://videos.home/compare?test=0465" target="_blank" rel="noopener"' in nav
    assert "<b>Vote the 20 pairs</b>" in nav and "<small>the 20 pairs of this test, blind</small>" in nav
    assert "<b>Watch the films</b>" in nav and nav.count("<small>") == 1
    # The digest is Markdown, rendered like the detail.
    assert "<h2>Findings to publish</h2>" in body and "<td>bang</td>" in body


def test_a_question_with_neither_field_has_no_links_or_digest(conn, http):
    body = _page(http, _ask(conn, summary="Plain.", links=[], digest="")["id"])
    assert 'class="links"' not in body and 'class="md digest"' not in body


# E-3 (R-4)

def test_report_and_answered_question_show_links_under_the_title_and_digest_after_the_summary(conn, http):
    post = store.create_entry(
        conn, "post", validate_request({"title": "Test 0465 finished", "summary": "Findings ready.",
                                        "links": LINKS, "digest": DIGEST, "detail": "Run log. " * 120}, "post"),
        script="nightly",
    )
    ask = _ask(conn, summary="Publish or vote first.", links=LINKS, digest=DIGEST)
    store.answer(conn, ask["id"], "publish", via="web")
    for entry in (post, ask):
        body = _page(http, entry["id"])
        links, summary, digest = _at(body, 'class="links"'), _at(body, 'class="md sum"'), _at(body, 'class="md digest"')
        assert links < summary < digest, entry["kind"]
        assert not _folded(body, links) and not _folded(body, digest), entry["kind"]
        # The links row comes right after the title, and the digest right after the summary.
        assert re.search(r'</h1><nav class="links"', body), entry["kind"]
        assert re.search(r'class="md sum">[\s\S]*?</div><div class="md digest">', body), entry["kind"]


# E-4 (R-5)

def test_update_sets_links_digest_and_picture_and_the_page_shows_them(inbox_db, monkeypatch, capsys):
    _stdin(monkeypatch, {"title": "Publish the findings?", "control": CHOICE, "digest": "old digest"})
    assert main(["ask", *ASKER]) == EXIT_OK
    eid = _out(capsys)["entry"]
    _stdin(monkeypatch, {"digest": "The **new** digest.", "links": LINKS, "picture": "asked"})
    assert main(["update", eid]) == EXIT_OK
    assert _out(capsys)["fields"] == ["digest", "links", "picture"]
    conn = db.connect()
    server = make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        body = _page(server.server_address, eid)
    finally:
        server.shutdown()
        server.server_close()
    assert "The <strong>new</strong> digest." in body and "old digest" not in body
    assert "<b>Watch the films</b>" in body
    assert store.get_entry(conn, eid)["picture"] == "asked"
    # Emptying removes them.
    store.update_entry(conn, eid, {"links": [], "digest": "", "picture": None})
    got = store.get_entry(conn, eid)
    assert got["links"] is None and got["digest"] is None and got["picture"] is None
    conn.close()


def test_update_refuses_bad_fields_and_picture_on_a_post(conn):
    with pytest.raises(ValidationError, match=re.escape("links[0].url must be an HTTP(S) URL")):
        validate_update({"links": [{"label": "x", "url": "javascript:x"}]})
    post = store.create_entry(conn, "post", validate_request({"title": "Report"}, "post"), script="nightly")
    with pytest.raises(ValidationError, match='only a question takes "picture"'):
        store.update_entry(conn, post["id"], {"picture": "asked"})


def _stub_crafter(monkeypatch, rewrite):
    monkeypatch.setattr(improve, "start_crafter", lambda entry_id, round_num, brief: {"round": round_num, "pid": 90001})
    monkeypatch.setattr(improve, "pid_alive", lambda pid: False)
    monkeypatch.setattr(improve, "recover_context", lambda entry: {})
    monkeypatch.setattr(improve, "_read_result", lambda inflight: {"update": rewrite})


def test_improve_brief_shows_links_digest_and_picture(conn, monkeypatch):
    entry = _ask(conn, links=LINKS, digest=DIGEST, picture="asked")
    brief = improve.build_brief(store.get_entry(conn, entry["id"]), 1, None, {})
    assert "### Current links" in brief and "https://videos.home/films/0465" in brief
    assert "### Current digest" in brief and "The bang motion wins 14 of 20 pairs." in brief
    assert 'Current picture placement: "asked"' in brief
    assert "Only title, summary, digest, links, picture, context, detail, and html are accepted." in brief


def test_improve_refuses_a_rewrite_that_drops_a_link_unless_the_feedback_asks(conn, monkeypatch):
    entry = _ask(conn, links=LINKS, digest=DIGEST)
    rewrite = {"digest": "Shorter digest.", "links": LINKS[:1]}
    _stub_crafter(monkeypatch, rewrite)

    improve.request_improve(conn, entry["id"])
    assert improve.advance_entry(conn, entry["id"]) == "failed"
    saved = store.get_entry(conn, entry["id"])
    error = saved["improve"]["rounds"][-1]["error"]
    assert '"Watch the films"' in error and "feedback" in error, error
    assert saved["links"] == LINKS and saved["digest"] == DIGEST

    improve.request_improve(conn, entry["id"], feedback="drop the films link")
    assert improve.advance_entry(conn, entry["id"]) == "done"
    saved = store.get_entry(conn, entry["id"])
    assert saved["links"] == LINKS[:1] and saved["digest"] == "Shorter digest."


def test_improve_rewrite_without_links_keeps_them_and_may_set_picture(conn, monkeypatch):
    entry = _ask(conn, links=LINKS)
    _stub_crafter(monkeypatch, {"digest": "Now with a digest.", "picture": "asked"})
    improve.request_improve(conn, entry["id"], feedback="make it shorter")
    assert improve.advance_entry(conn, entry["id"]) == "done"
    saved = store.get_entry(conn, entry["id"])
    assert saved["links"] == LINKS and saved["digest"] == "Now with a digest." and saved["picture"] == "asked"


def test_dropped_links_needs_the_feedback_to_ask_to_drop_the_link():
    row = {"links": LINKS}
    assert improve.dropped_links(row, {"links": []}, "make it shorter") == LINKS
    # Naming the links is not asking to drop them.
    assert improve.dropped_links(row, {"links": []}, "make the links clearer") == LINKS
    assert improve.dropped_links(row, {"links": LINKS[:1]}, "explain the films better") == LINKS[1:]
    assert improve.dropped_links(row, {"links": LINKS[:1]}, "tira o link dos filmes") == []
    assert improve.dropped_links(row, {"links": []}, "remove the links") == []
    assert improve.dropped_links(row, {"links": LINKS[:1]}, "no need for the films link") == []
    assert improve.dropped_links(row, {"links": LINKS[:1]}, f"drop {LINKS[1]['url']}") == []
    assert improve.dropped_links(row, {"title": "x"}, None) == []


def test_dropped_links_matches_each_link_by_its_own_name():
    """R-5 review (2026-12-24): one drop word plus the word "link" let a rewrite drop every link."""
    row = {"links": LINKS}
    vote, films = LINKS
    # Naming one link lets the rewrite drop that link only.
    assert improve.dropped_links(row, {"links": [films]}, "drop the films link") == [vote]
    assert improve.dropped_links(row, {"links": []}, "drop the films link") == [vote]
    # Saying to keep the links, or that they are fine, drops none of them.
    assert improve.dropped_links(row, {"links": []}, "keep the links, cut the detail") == LINKS
    assert improve.dropped_links(row, {"links": []}, "make the summary shorter without changing the links") == LINKS
    assert improve.dropped_links(row, {"links": []}, "replace the jargon in the summary, the links are fine") == LINKS


def test_dropped_links_reads_each_clause_of_the_feedback_on_its_own():
    row = {"links": LINKS}
    vote, films = LINKS
    assert improve.dropped_links(row, {"links": [vote]}, "keep the vote link and drop the films link") == []
    assert improve.dropped_links(row, {"links": []}, "drop the films link, keep the rest") == [vote]
    assert improve.dropped_links(row, {"links": [vote]}, "leave out the films link") == []
    assert improve.dropped_links(row, {"links": []}, "leave the links as they are and cut the detail") == LINKS
    # A piece that only names a link belongs to the clause before it; one that says more about them does not.
    assert improve.dropped_links(row, {"links": []}, "drop the films link and the vote link") == []
    assert improve.dropped_links(row, {"links": []}, "drop the films link, the vote one too") == []
    assert improve.dropped_links(row, {"links": []}, "cut the jargon and the links look cluttered") == LINKS
    # A label word outside a mention of a link is not a link.
    assert improve.dropped_links(row, {"links": [vote]}, "cut the detail about the films") == [films]
    # "except" makes the clause unclear, so nothing in it is dropped.
    assert improve.dropped_links(row, {"links": [films]}, "remove the links except the films one") == [vote]
    # Plain "links" covers them all only when the feedback names none of them.
    assert improve.dropped_links(row, {"links": []}, "remove the links, the films one first") == LINKS
    # "link" alone is one link: it names none when the entry has two.
    assert improve.dropped_links(row, {"links": [films]}, "drop the link") == [vote]
    assert improve.dropped_links({"links": [films]}, {"links": []}, "drop the link") == []
    # A word two labels share names neither.
    twins = [{"label": "Vote the pairs", "url": "https://a.home/1"}, {"label": "Vote results", "url": "https://a.home/2"}]
    assert improve.dropped_links({"links": twins}, {"links": []}, "drop the vote link") == twins


def test_dropped_links_drops_only_what_the_drop_word_is_said_of():
    row = {"links": LINKS}
    vote, films = LINKS
    # The links are named in the clause, but something else is dropped.
    for feedback in (
        "shorten it without the links changing",
        "remove nothing from the links",
        "remove the duplicated sentence about the links",
        "swap the order of the links",
        "cut the links section from the detail",
        "remove the links from the summary",
        "cut the paragraph that mentions the films link",
        "the jargon around the links is not needed",
        "remove no links",
    ):
        assert improve.dropped_links(row, {"links": []}, feedback) == LINKS, feedback
    # The links themselves are dropped.
    assert improve.dropped_links(row, {"links": []}, "the links are not needed") == []
    assert improve.dropped_links(row, {"links": []}, "remove all the links from the question") == []
    assert improve.dropped_links(row, {"links": [vote]}, "the films link is not needed") == []
    assert improve.dropped_links(row, {"links": [films]}, "get rid of the vote link") == []
    assert improve.dropped_links(row, {"links": [films]}, "the summary without the vote link") == []


def test_dropped_links_reads_portuguese_feedback():
    row = {"links": LINKS}
    vote, films = LINKS
    assert improve.dropped_links(row, {"links": []}, "tira os links") == []
    assert improve.dropped_links(row, {"links": []}, "mantém os links, corta o detalhe") == LINKS
    assert improve.dropped_links(row, {"links": []}, "encurta o resumo sem mexer nos links") == LINKS
    assert improve.dropped_links(row, {"links": []}, "não tira os links") == LINKS
    assert improve.dropped_links(row, {"links": [vote]}, "deixa de fora o link dos filmes") == []
    assert improve.dropped_links(row, {"links": []}, "deixa os links e corta o detalhe") == LINKS


# E-5 (R-6)

def test_the_telegram_card_lists_each_link_label_and_url():
    entry = {"id": "av-q1504", "title": "Publish the findings?", "priority": "urgent", "kind": "ask",
             "control": CHOICE, "links": LINKS, "asker": {"project": "/x/am-videos"}}
    text = card(entry, ui="https://inbox.home/e/av-q1504")
    for link in LINKS:
        assert link["label"] in text and link["url"] in text
    lines = text.splitlines()
    assert lines[2] == "• Vote the 20 pairs: https://videos.home/compare?test=0465"
    assert lines[3] == "• Watch the films: https://videos.home/films/0465"
    assert "links" not in card({**entry, "links": None}, ui="https://inbox.home/e/av-q1504")


def test_a_pushed_card_has_the_links(conn, monkeypatch):
    sent = []
    monkeypatch.setenv("AGENT_INBOX_TELEGRAM_TO", "telegram")
    monkeypatch.setattr("agent_inbox.notify.hermes_card", lambda to, text, pairs: sent.append(text) or {"ok": True})
    store.create_entry(
        conn, "ask", validate_request({"title": "Publish?", "control": CHOICE, "priority": "urgent", "links": LINKS}, "ask"),
        engine="claude", session_id="s-1",
    )
    notify.push_pending(conn, ui="https://inbox.home")
    assert sent and "https://videos.home/films/0465" in sent[0]


# R-8, on a plain page (the browser test checks the placement at 390 and 1280 px)

def test_asked_picture_sits_above_the_answer_captioned_answer_below(conn, http):
    asked = _ask(conn, html="<p>pairs</p>", picture="asked", digest=DIGEST)
    body = _page(http, asked["id"])
    frame, form = _at(body, '<div class="frame">'), _at(body, '<legend>Your answer</legend>')
    assert _at(body, 'class="md digest"') < frame < form and not _folded(body, frame)
    assert "<p>Answer below.</p>" in body and "Reference only" not in body
    assert '<details class="bg"' not in body
    plain = _ask(conn, html="<p>pairs</p>", digest=DIGEST)
    body = _page(http, plain["id"])
    frame = _at(body, '<div class="frame">')
    assert _at(body, '<legend>Your answer</legend>') < frame and _folded(body, frame)
    assert "Reference only. Answer above." in body


# R-9: inline pictures, clips and sounds

def _with_files(conn, tmp_path, fields, names):
    blobs = {".png": PNG, ".jpg": b"\xff\xd8\xff\xe0" + b"\x00" * 64, ".mp4": MP4, ".mp3": b"ID3\x04\x00" + b"\x01" * 200,
             ".md": b"# the list\n"}
    for name in names:
        (tmp_path / name).write_bytes(blobs[name[name.rfind("."):]])
    return store.create_entry(
        conn, "ask", validate_request({"title": "Which moments are defects?", "control": CHOICE, **fields}, "ask"),
        engine="claude", session_id="s-1", files=artifacts.to_items([str(tmp_path / n) for n in names], None),
    )


def test_digest_draws_attached_media_inline_and_keeps_text_links(conn, http, tmp_path):
    digest = (
        "Q1. Is the entry too fast?\n\n![The entry, 7.4–7.8 s](artifact:q1.mp4)\n\n"
        "Q2. Does the seal land? ![The seal](artifact:seal.jpg) Look at its edge.\n\n"
        "Q3. Listen: ![The hit](artifact:hit.mp3)\n\nThe defects: [the list](artifact:list.md)."
    )
    entry = _with_files(conn, tmp_path, {"digest": digest}, ["q1.mp4", "seal.jpg", "hit.mp3", "list.md"])
    body = _page(http, entry["id"])
    video = re.search(r'<figure class="inline-media"><video src="([^"]+)" ([^>]*)></video><figcaption>([^<]*)</figcaption></figure>', body)
    assert video, body
    sha = next(item["sha256"] for item in store.get_entry(conn, entry["id"])["artifacts"] if item["name"] == "q1.mp4")
    assert video.group(1).endswith(f"/h/{entry['id']}/a/q1.mp4?h={sha[:12]}"), video.group(1)
    assert "controls playsinline preload=\"metadata\"" in video.group(2)
    assert video.group(3) == "The entry, 7.4–7.8 s"
    assert re.search(r'<figure class="inline-media"><a href="[^"]+/a/seal.jpg\?h=[^"]*"[^>]*data-image="seal.jpg"[^>]*>'
                     r'<img src="[^"]+" alt="The seal"></a><figcaption>The seal</figcaption></figure>', body)
    assert re.search(r'<figure class="inline-media"><audio src="[^"]+/a/hit.mp3\?h=[^"]*" controls preload="metadata"', body)
    # The figure never sits inside a paragraph: the paragraph splits around it.
    assert "<p>Q2. Does the seal land?</p><figure" in body and "</figure><p>Look at its edge.</p>" in body
    assert not re.search(r"<p>(?:(?!</p>).)*<figure", body, re.S)
    # The text file stays a link that opens the viewer.
    assert re.search(r'<a class="art-link" href="/e/[^"]+/a/list.md" data-artifact="list.md"[^>]*>the list</a>', body)
    # Drawn inline, so not repeated: no frame, no attached-files row for them.
    assert '<div class="frame">' not in body and "Attached files" not in body
    # Above the answer.
    assert body.find('class="inline-media"') < body.find('<legend>Your answer</legend>')


def test_detail_draws_media_inline_too_and_a_missing_one_says_so(conn, http, tmp_path):
    entry = _with_files(conn, tmp_path, {"detail": "![Before](artifact:before.png)\n\n![Gone](artifact:gone.png)"}, ["before.png"])
    body = _page(http, entry["id"])
    assert '<img src="' in body and 'alt="Before"' in body and "<figcaption>Before</figcaption>" in body
    assert '<span class="art-missing">Gone [missing artifact: gone.png]</span>' in body
    assert 'src="artifact:' not in body


def test_inline_media_only_some_files_keeps_the_frame_for_the_rest(conn, http, tmp_path):
    entry = _with_files(conn, tmp_path, {"digest": "![One](artifact:one.png)"}, ["one.png", "two.png"])
    body = _page(http, entry["id"])
    assert '<div class="frame">' in body
    files = re.search(r'<section class="attachments"[\s\S]*?</section>', body).group(0)
    assert "two.png" in files and "one.png" not in files


def _frame_page(entry_id: str) -> str:
    server = frame.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        client = HTTPConnection(*server.server_address, timeout=5)
        client.request("GET", f"/h/{entry_id}")
        resp = client.getresponse()
        assert resp.status == 200
        return resp.read().decode()
    finally:
        server.shutdown()
        server.server_close()


def test_the_frame_skips_a_file_the_text_draws_inline(conn, tmp_path):
    entry = _with_files(conn, tmp_path, {"digest": "![One](artifact:one.png)"}, ["one.png", "two.png"])
    page = _frame_page(entry["id"])
    assert "/a/two.png" in page and "/a/one.png" not in page


def test_drawn_inline_reads_the_text_as_the_page_renders_it():
    items = [{"name": n, "kind": k} for n, k in (("a.png", "image"), ("b.mp4", "video"), ("c.md", "text"), ("d.png", "image"))]
    entry = {"summary": "![A](artifact:a.png)", "context": "`![D](artifact:d.png)` in code",
             "detail": "![B](artifact:b.mp4) and ![C](artifact:c.md)"}
    assert artifacts.drawn_inline(entry, items) == {"a.png", "b.mp4"}


# E-10 (R-10, R-11), E-11 (R-12), E-12 (R-13): the header

ANA_SOURCE = {"kind": "ana-issue", "project": "am-videos", "id": "0465", "title": "The bang-motion test"}
ROOT = {"id": "tp-root", "title": "Self-sufficient inbox questions", "kind": "intent"}
PLAN = {"id": "tp-plan", "title": "Write the plan", "kind": "topic"}


def _main_head(body: str) -> str:
    """What the main column holds before the title."""
    return body.split("<main>", 1)[1].split('<h1 class="title">', 1)[0]


def _origins(monkeypatch, title="Video review"):
    monkeypatch.setattr("agent_inbox.reach.session_origins",
                        lambda entries: {"s-1": {"state": "live", "title": title, "project": "am-videos"}})


def test_nothing_sits_above_the_title_and_there_is_no_about_box(conn, http, fake_registry, monkeypatch):
    monkeypatch.delenv("INBOX_ANA_PANEL_URL", raising=False)
    _origins(monkeypatch)
    fake_registry.replies["topic-path"] = [ROOT, PLAN]
    about = _ask(conn, source=ANA_SOURCE, topic="tp-plan")
    loose = _ask(conn)
    post = store.create_entry(conn, "post", validate_request({"title": "Test 0465 finished", "summary": "Done."}, "post"),
                              engine="claude", session_id="s-1")
    for entry in (about, loose, post):
        body = _page(http, entry["id"])
        assert _main_head(body).strip() == "", (entry["kind"], _main_head(body)[:200])
        assert 'class="about"' not in body and "Asked from" not in body, entry["kind"]
    # The report's topic path is still on the page, under the title.
    body = _page(http, post["id"])
    assert body.index('<h1 class="title">') < _at(body, 'class="crumbs"') < _at(body, 'class="meta sub"')


def test_the_source_is_the_first_button_under_the_title(conn, http, monkeypatch):
    monkeypatch.delenv("INBOX_ANA_PANEL_URL", raising=False)
    ask = _ask(conn, source=ANA_SOURCE, links=LINKS)
    post = store.create_entry(conn, "post", validate_request(
        {"title": "Test 0465 finished", "summary": "Done.", "source": ANA_SOURCE}, "post"), script="nightly")
    for entry, count in ((ask, 3), (post, 1)):
        body = _page(http, entry["id"])
        row = re.search(r'</h1>(<nav class="links" aria-label="Links to open">[\s\S]*?</nav>)', body)
        assert row, entry["kind"]
        buttons = re.findall(r"<a [\s\S]*?</a>", row.group(1))
        assert len(buttons) == count, entry["kind"]
        assert buttons[0].startswith('<a href="https://ana.home/#/issues/am-videos/0465" target="_blank" rel="noopener">')
        assert "<b>am-videos · 0465</b>" in buttons[0] and "<small>The bang-motion test</small>" in buttons[0]
        if count == 3:
            assert "<b>Vote the 20 pairs</b>" in buttons[1] and "<b>Watch the films</b>" in buttons[2]
        assert "Open source" not in body, entry["kind"]


def test_a_source_with_no_address_is_a_plain_line_under_the_title(conn, http):
    source = {"kind": "file", "project": "agent-tools", "id": "README.md", "title": "Readme"}
    body = _page(http, _ask(conn, source=source, links=LINKS)["id"])
    assert '</h1><p class="source-line">agent-tools · README.md Readme</p><nav class="links"' in body


def test_the_intent_shows_with_the_session_pill_once(conn, http, fake_registry, monkeypatch):
    _origins(monkeypatch)
    fake_registry.replies["topic-path"] = [ROOT, PLAN]
    body = _page(http, _ask(conn, source=ANA_SOURCE)["id"])
    origin = body.split('<div class="entry-origin">', 1)[1].split("</div>", 1)[0]
    assert origin.index('class="origin-pill"') < origin.index("Working on: Self-sufficient inbox questions")
    # Said once in the entry itself; the bar's intent filter lists it too.
    main = body.split("<main>", 1)[1].split("</main>", 1)[0]
    assert main.count("Self-sufficient inbox questions") == 1

    # The same as the session's own title, or as the item's title: said once already.
    _origins(monkeypatch, title="Self-sufficient inbox questions")
    body = _page(http, _ask(conn, source=ANA_SOURCE)["id"])
    assert "Working on:" not in body
    _origins(monkeypatch)
    fake_registry.replies["topic-path"] = [{**ROOT, "title": "The bang-motion test"}]
    body = _page(http, _ask(conn, source=ANA_SOURCE)["id"])
    assert "Working on:" not in body


def test_an_explicit_topic_path_shows_its_crumbs_under_the_title(conn, http, fake_registry, monkeypatch):
    _origins(monkeypatch)
    fake_registry.replies["topic-path"] = [ROOT, PLAN]
    body = _page(http, _ask(conn, topic="tp-plan")["id"])
    crumbs = '<nav class="crumbs" aria-label="Topic"><ol><li>Self-sufficient inbox questions</li><li>Write the plan</li></ol></nav>'
    assert crumbs in body
    assert body.index('<h1 class="title">') < body.index('<div class="entry-origin">') < body.index(crumbs)


def test_a_link_to_the_source_item_is_not_drawn_twice(conn, http, monkeypatch):
    monkeypatch.delenv("INBOX_ANA_PANEL_URL", raising=False)
    item = {"label": "Item 0465", "url": "https://ana.home/#/issues/am-videos/0465", "note": "the test's ana item"}
    body = _page(http, _ask(conn, source=ANA_SOURCE, links=[item, *LINKS])["id"])
    row = re.search(r'<nav class="links"[\s\S]*?</nav>', body).group(0)
    assert row.count('href="https://ana.home/#/issues/am-videos/0465"') == 1 and "Item 0465" not in row
    assert row.count("<a ") == 3
