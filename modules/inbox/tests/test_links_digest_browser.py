"""links, digest, an asked picture and inline clips on an open question, in a real headless Chrome at
390 px and 1280 px (agent-tools 0181 E-2, E-8, E-9).

Each page is loaded with tests/visual/cdpshot.mjs, which emulates the width, fails when the page scrolls
sideways, and runs a probe in the page. With SHOTS set to a directory, the full-page PNGs land there
(SHOT_SCHEME=dark takes them in dark mode).

Skipped when Chrome or Node is missing. Runs the web and frame handlers on free ports, not the live inbox."""
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from agent_inbox import artifacts, frame, store, web
from agent_inbox.validate import validate_request

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
SHOT = Path(__file__).parent / "visual" / "cdpshot.mjs"
FIXTURES = Path(__file__).parent / "fixtures"
WIDTHS = ((390, 844), (1280, 800))
pytestmark = pytest.mark.skipif(
    not (shutil.which("node") and Path(CHROME).exists()), reason="needs Node and Google Chrome",
)
CHOICE = {"type": "choice", "options": [
    {"id": "publish", "label": "Publish the findings as drafted", "recommended": True},
    {"id": "revise", "label": "Revise the findings first"},
    {"id": "vote", "label": "Vote the 20 pairs blind first"},
]}
LINKS = [
    {"label": "Vote the 20 pairs", "url": "https://videos.home/compare?test=0465", "note": "the 20 pairs of this test, blind"},
    {"label": "Watch the films", "url": "https://videos.home/films/0465", "note": "all 40 renders, with sound"},
]
# 66 words, like av-q1504's.
SUMMARY = (
    "The bang-motion test rendered 20 pairs of films, each pair the same scene with and without the bang "
    "motion. The producer judged them and drafted findings: the bang motion reads better in 14 of 20 pairs, "
    "worse in 2, and the same in 4. You can publish the findings as drafted, revise them, or vote "
    "all 20 pairs blind yourself before anything at all is published."
)
DIGEST = "\n\n".join([
    "## Findings to publish",
    "The bang motion makes the hit read as a hit in 14 of 20 pairs. In those, the camera snaps a few frames "
    "after contact, and the eye lands on the impact instead of the follow-through.",
    "| Verdict | Pairs |\n|---|---|\n| Bang reads better | 14 |\n| Bang reads worse | 2 |\n| No difference | 4 |",
    "It reads worse in pairs 7 and 15, both slow scenes where the snap breaks the calm. The four with no "
    "difference are wide shots, where the snap is too small to see. The draft recommends the bang motion by "
    "default for close and medium shots, and never for slow scenes, until a second test covers them. "
    "Publishing makes it the default for every new film from tomorrow's batch on, and the producer "
    "stops rendering the version without it.",
])
CONTEXT = "Item 0465 tests whether a camera snap on impact (the bang motion) makes hits read better."
DETAIL = "\n\n".join(
    f"Pair {n}: scene {n}, rendered twice at 24 fps with the same seed. The producer watched each pair "
    "three times, once at full speed, once at half speed and once muted, and wrote down which one made the "
    "hit easier to read, with the moment that decided it. " * 2
    for n in range(1, 21)
)
PAGE = "<h3>The 20 pairs</h3><div style='height:420px;background:#e5e7eb'>pairs grid</div>"

ORDER_PROBE = """(async () => {
  const q = (s) => document.querySelector(s);
  const box = (el) => { const r = el.getBoundingClientRect(); return { top: r.top + scrollY, height: r.height, left: r.left, right: r.right }; };
  const follows = (a, b) => !!(a && b && (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING));
  const folded = (el) => !!el && !!el.parentElement.closest("details");
  const title = q("main h1.title"), sum = q(".md.sum"), links = q("nav.links"), digest = q(".md.digest"), form = q('form[action*="/answer"]'), bg = q("details.bg");
  const ctx = [...document.querySelectorAll("details.entry-fold")].find((d) => d.querySelector("summary").textContent.includes("Remember the context"));
  return {
    found: { title: !!title, sum: !!sum, links: !!links, digest: !!digest, ctx: !!ctx, form: !!form, bg: !!bg },
    inOrder: [follows(title, links), follows(links, sum), follows(sum, digest), follows(digest, ctx), follows(ctx, form), follows(form, bg)],
    // What the main column shows above the title: nothing (0181 R-11).
    aboveTitle: title ? [...title.parentElement.children].slice(0, [...title.parentElement.children].indexOf(title)).filter((el) => el.checkVisibility()).map((el) => el.outerHTML.slice(0, 80)) : null,
    linkAfterTitle: !!(title && title.nextElementSibling === links),
    labels: links ? [...links.querySelectorAll("a b")].map((b) => b.textContent) : [],
    folded: { links: folded(links), digest: folded(digest) },
    shown: { links: links && links.checkVisibility(), digest: digest && digest.checkVisibility() },
    buttons: links ? [...links.querySelectorAll("a")].map(box) : [],
    notes: links ? [...links.querySelectorAll("a small")].map((s) => s.textContent) : [],
    vw: innerWidth, sw: document.documentElement.scrollWidth,
  };
})()"""

FRAME_PROBE = """(async () => {
  const q = (s) => document.querySelector(s);
  const iframe = q(".frame iframe"), form = q('form[action*="/answer"]');
  for (let i = 0; i < 40 && iframe && iframe.getBoundingClientRect().height === 0 && !iframe.closest("details:not([open])"); i++)
    await new Promise((r) => setTimeout(r, 100));
  return {
    frame: !!iframe,
    beforeForm: !!(iframe && form && (iframe.compareDocumentPosition(form) & Node.DOCUMENT_POSITION_FOLLOWING)),
    inDetails: !!(iframe && iframe.closest("details")),
    inBackground: !!(iframe && iframe.closest("details.bg")),
    caption: iframe ? iframe.parentElement.querySelector(":scope > p:not(.frame-fail)").textContent : null,
    height: iframe ? iframe.getBoundingClientRect().height : null,
    vw: innerWidth, sw: document.documentElement.scrollWidth,
  };
})()"""

MEDIA_PROBE = """(async () => {
  const q = (s) => document.querySelector(s);
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const form = q('form[action*="/answer"]');
  const before = (el) => !!(el && form && (el.compareDocumentPosition(form) & Node.DOCUMENT_POSITION_FOLLOWING));
  const video = q(".md.digest figure.inline-media video"), img = q(".md.digest figure.inline-media img");
  for (let i = 0; i < 50 && video && video.readyState < 1; i++) await wait(100);
  for (let i = 0; i < 50 && img && !img.complete; i++) await wait(100);
  const figure = (el) => {
    if (!el) return null;
    const fig = el.closest("figure"), cap = fig.querySelector("figcaption"), r = el.getBoundingClientRect(), c = cap.getBoundingClientRect();
    return { caption: cap.textContent, captionUnder: c.top >= r.bottom - 1, width: r.width, column: fig.parentElement.getBoundingClientRect().width,
             inParagraph: !!fig.closest("p"), folded: !!fig.closest("details"), aboveAnswer: before(fig) };
  };
  const link = [...document.querySelectorAll(".md.digest a")].find((a) => a.textContent === "the list");
  const out = {
    video: video && { ...figure(video), controls: video.controls, playsInline: video.playsInline, preload: video.getAttribute("preload"),
                      readyState: video.readyState, error: video.error && video.error.code, videoWidth: video.videoWidth },
    img: img && { ...figure(img), natural: img.naturalWidth },
    link: link && { artifact: link.dataset.artifact, href: link.getAttribute("href") },
    frame: !!q(".frame iframe"),
    vw: innerWidth, sw: document.documentElement.scrollWidth,
  };
  if (link) {
    link.click();
    const text = () => q("dialog.viewer[open] .viewer-text")?.textContent || "";
    for (let i = 0; i < 50 && (!text() || text().startsWith("Loading")); i++) await wait(100);
    const dialog = q("dialog.viewer");
    out.viewer = { open: dialog.open, name: q(".viewer-name").textContent, text: q(".viewer-text").textContent };
    dialog.close();
  }
  return out;
})()"""


def _serve(make):
    server = make("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def pages(conn, monkeypatch):
    ui, pic = _serve(web.make_server), _serve(frame.make_server)
    origin = f"http://127.0.0.1:{ui.server_address[1]}"
    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    monkeypatch.setenv("INBOX_UI_ORIGIN", origin)
    monkeypatch.setenv("INBOX_FRAME_ORIGIN", f"http://127.0.0.1:{pic.server_address[1]}")
    yield origin
    for server in (ui, pic):
        server.shutdown()
        server.server_close()


def _ask(conn, fields: dict, files: tuple[str, ...] | list[str] = ()) -> dict:
    entry = store.create_entry(
        conn, "ask", validate_request({"title": "Publish the bang-motion findings?", "control": CHOICE, **fields}, "ask"),
        engine="claude", session_id="s-1", files=artifacts.to_items(list(files), None),
    )
    conn.execute("UPDATE entries SET delivery = delivery || '{\"reachability\": \"live\"}' WHERE id = %s", (entry["id"],))
    return entry


def _probe(url: str, probe: str, shot: str, width: int, height: int) -> dict:
    shots = Path(os.environ.get("SHOTS") or "/dev/null")
    env = {**os.environ, "CHROME": CHROME, "PROBE": probe}
    if not os.environ.get("SHOTS"):
        env["NOSHOT"] = "1"
    proc = subprocess.run(
        ["node", str(SHOT), str(shots / f"{shot}-{width}.png"), url, str(width), str(height), os.environ.get("SHOT_SCHEME", "light")],
        capture_output=True, text=True, timeout=60, env=env,
    )
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("PROBE ")), None)
    assert line, (proc.returncode, proc.stdout, proc.stderr)
    # cdpshot exits 3 when the page scrolls sideways or the viewport is not the one asked for.
    assert proc.returncode == 0, proc.stdout
    return json.loads(line[len("PROBE "):])


def test_links_and_digest_come_between_the_summary_and_the_answer_unfolded(conn, pages, monkeypatch):
    """E-2: title, links (the source first), summary, digest, Remember the context, the answer form,
    Background; nothing above the title, nothing folded."""
    monkeypatch.delenv("INBOX_ANA_PANEL_URL", raising=False)
    source = {"kind": "ana-issue", "project": "am-videos", "id": "0465", "title": "The bang-motion test"}
    entry = _ask(conn, {"summary": SUMMARY, "links": LINKS, "digest": DIGEST, "context": CONTEXT, "detail": DETAIL,
                        "html": PAGE, "source": source})
    assert len(SUMMARY.split()) == 66 and 140 <= len(DIGEST.split()) <= 160 and len(DETAIL.split()) >= 1300
    for width, height in WIDTHS:
        m = _probe(f"{pages}/e/{entry['id']}", ORDER_PROBE, "e2-order", width, height)
        assert all(m["found"].values()), (width, m)
        assert m["inOrder"] == [True] * 6, (width, m)
        assert m["aboveTitle"] == [] and m["linkAfterTitle"], (width, m)
        assert m["labels"] == ["am-videos · 0465", *(link["label"] for link in LINKS)], (width, m)
        assert m["folded"] == {"links": False, "digest": False}, (width, m)
        assert m["shown"] == {"links": True, "digest": True}, (width, m)
        assert len(m["buttons"]) == 3 and all(b["height"] >= 44 for b in m["buttons"]), (width, m)
        assert all(b["left"] >= 0 and b["right"] <= m["vw"] for b in m["buttons"]), (width, m)
        assert m["notes"] == [source["title"], *(link["note"] for link in LINKS)], (width, m)
        assert m["sw"] <= m["vw"], (width, m)
    # On a phone the three buttons stack; on a desktop they share a row.
    phone = _probe(f"{pages}/e/{entry['id']}", ORDER_PROBE, "e2-order-again", 390, 844)
    assert len({round(b["top"]) for b in phone["buttons"]}) == 3, phone
    desk = _probe(f"{pages}/e/{entry['id']}", ORDER_PROBE, "e2-order-again", 1280, 800)
    assert len({round(b["top"]) for b in desk["buttons"]}) == 1, desk


def test_an_asked_picture_shows_above_the_answer_and_a_plain_one_in_background(conn, pages):
    """E-8: with "picture": "asked" the frame comes before the form, in no fold, captioned "Answer below."."""
    asked = _ask(conn, {"summary": SUMMARY, "digest": DIGEST, "html": PAGE, "detail": DETAIL, "picture": "asked"})
    plain = _ask(conn, {"summary": SUMMARY, "digest": DIGEST, "html": PAGE, "detail": DETAIL})
    for width, height in WIDTHS:
        m = _probe(f"{pages}/e/{asked['id']}", FRAME_PROBE, "e8-asked", width, height)
        assert m["frame"] and m["beforeForm"] and not m["inDetails"], (width, m)
        assert m["caption"] == "Answer below.", (width, m)
        assert m["height"] >= 400, (width, m)
        m = _probe(f"{pages}/e/{plain['id']}", FRAME_PROBE, "e8-plain", width, height)
        assert m["frame"] and not m["beforeForm"] and m["inBackground"], (width, m)
        assert m["caption"] == "Reference only. Answer above.", (width, m)


def test_digest_clips_and_frames_play_inline_above_the_answer(conn, pages, tmp_path):
    """E-9: a video with controls and an image, each captioned, above the form; the text file stays a link to the viewer."""
    shutil.copy(FIXTURES / "clip.mp4", tmp_path / "q1.mp4")
    shutil.copy(FIXTURES / "seal.jpg", tmp_path / "seal.jpg")
    (tmp_path / "list.md").write_text("# Known defects\n\n- the entry is too fast\n- the seal lands late\n")
    digest = (
        "Q1. Is the entry too fast?\n\n![The entry, 7.4–7.8 s](artifact:q1.mp4)\n\n"
        "Q2. Does the seal land on the beat?\n\n![The seal](artifact:seal.jpg)\n\n"
        "The defects found so far: [the list](artifact:list.md)."
    )
    entry = _ask(conn, {"summary": "Two moments to judge.", "digest": digest},
                 [str(tmp_path / n) for n in ("q1.mp4", "seal.jpg", "list.md")])
    for width, height in WIDTHS:
        m = _probe(f"{pages}/e/{entry['id']}", MEDIA_PROBE, "e9-media", width, height)
        video, img = m["video"], m["img"]
        assert video and video["controls"] and video["playsInline"] and video["preload"] == "metadata", (width, m)
        assert video["readyState"] >= 1 and video["error"] is None and video["videoWidth"] == 160, (width, m)
        assert video["caption"] == "The entry, 7.4–7.8 s" and video["captionUnder"], (width, m)
        assert img and img["natural"] == 640 and img["caption"] == "The seal" and img["captionUnder"], (width, m)
        for media in (video, img):
            assert media["aboveAnswer"] and not media["folded"] and not media["inParagraph"], (width, m)
            assert abs(media["width"] - media["column"]) <= 1, (width, m)
        assert m["link"] == {"artifact": "list.md", "href": f"/e/{entry['id']}/a/list.md"}, (width, m)
        assert m["viewer"]["open"] and m["viewer"]["name"] == "list.md" and "the seal lands late" in m["viewer"]["text"], (width, m)
        # Every picture and clip is drawn by the text, so there is no frame repeating them.
        assert m["frame"] is False, (width, m)
        assert m["sw"] <= m["vw"], (width, m)
