"""links, digest, the picture and inline clips on an open question, in a real headless Chrome at
390 px and 1280 px (agent-tools 0181 E-2, E-8, E-9).

page_probe.py serves and loads the pages. Skipped when Chrome or Node is missing."""
import shutil

from page_probe import FIXTURES, WIDTHS, needs_chrome, pages, probe
from page_probe import ask as _new_ask

pytestmark = needs_chrome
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

def _ask(conn, fields: dict, files=()) -> dict:
    return _new_ask(conn, {"title": "Publish the bang-motion findings?", "control": CHOICE, **fields}, files)


ORDER_PROBE = """(async () => {
  const q = (s) => document.querySelector(s);
  const box = (el) => { const r = el.getBoundingClientRect(); return { top: r.top + scrollY, height: r.height, left: r.left, right: r.right }; };
  const follows = (a, b) => !!(a && b && (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING));
  const folded = (el) => !!el && !!el.parentElement.closest("details");
  const title = q("main h1.title"), sum = q(".md.sum"), links = q("nav.links"), digest = q(".md.digest"), form = q('form[action*="/answer"]'), frame = q("main .frame");
  const ctx = [...document.querySelectorAll("details.entry-fold")].find((d) => d.querySelector("summary").textContent.includes("Remember the context"));
  return {
    found: { title: !!title, sum: !!sum, links: !!links, digest: !!digest, ctx: !!ctx, form: !!form, frame: !!frame },
    inOrder: [follows(title, links), follows(links, sum), follows(sum, digest), follows(digest, ctx), follows(ctx, frame), follows(frame, form)],
    // What the main column shows above the title: nothing (0181 R-11).
    aboveTitle: title ? [...title.parentElement.children].slice(0, [...title.parentElement.children].indexOf(title)).filter((el) => el.checkVisibility()).map((el) => el.outerHTML.slice(0, 80)) : null,
    linkAfterTitle: !!(title && title.nextElementSibling === links),
    labels: links ? [...links.querySelectorAll("a b")].map((b) => b.textContent) : [],
    folded: { links: folded(links), digest: folded(digest), frame: folded(frame) },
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


def test_links_and_digest_come_between_the_summary_and_the_answer_unfolded(conn, pages, monkeypatch):
    """E-2: title, links (the source first), summary, digest, Remember the context, the picture, the answer
    form; nothing above the title, and only the context folded."""
    monkeypatch.delenv("INBOX_ANA_PANEL_URL", raising=False)
    source = {"kind": "ana-issue", "project": "am-videos", "id": "0465", "title": "The bang-motion test"}
    entry = _ask(conn, {"summary": SUMMARY, "links": LINKS, "digest": DIGEST, "context": CONTEXT, "detail": DETAIL,
                        "html": PAGE, "source": source})
    assert len(SUMMARY.split()) == 66 and 140 <= len(DIGEST.split()) <= 160 and len(DETAIL.split()) >= 1300
    for width, height in WIDTHS:
        m = probe(f"{pages}/e/{entry['id']}", ORDER_PROBE, "e2-order", width, height)
        assert all(m["found"].values()), (width, m)
        assert m["inOrder"] == [True] * 6, (width, m)
        assert m["aboveTitle"] == [] and m["linkAfterTitle"], (width, m)
        assert m["labels"] == ["am-videos · 0465", *(link["label"] for link in LINKS)], (width, m)
        assert m["folded"] == {"links": False, "digest": False, "frame": False}, (width, m)
        assert m["shown"] == {"links": True, "digest": True}, (width, m)
        assert len(m["buttons"]) == 3 and all(b["height"] >= 44 for b in m["buttons"]), (width, m)
        assert all(b["left"] >= 0 and b["right"] <= m["vw"] for b in m["buttons"]), (width, m)
        assert m["notes"] == [source["title"], *(link["note"] for link in LINKS)], (width, m)
        assert m["sw"] <= m["vw"], (width, m)
    # On a phone the three buttons stack; on a desktop they share a row.
    phone = probe(f"{pages}/e/{entry['id']}", ORDER_PROBE, "e2-order-again", 390, 844)
    assert len({round(b["top"]) for b in phone["buttons"]}) == 3, phone
    desk = probe(f"{pages}/e/{entry['id']}", ORDER_PROBE, "e2-order-again", 1280, 800)
    assert len({round(b["top"]) for b in desk["buttons"]}) == 1, desk


def test_a_picture_shows_above_the_answer_in_no_fold(conn, pages):
    """E-8, and 0191 R-2: marked "picture": "asked" or not, the frame comes before the form, in no fold,
    captioned "Answer below."."""
    asked = _ask(conn, {"summary": SUMMARY, "digest": DIGEST, "html": PAGE, "detail": DETAIL, "picture": "asked"})
    plain = _ask(conn, {"summary": SUMMARY, "digest": DIGEST, "html": PAGE, "detail": DETAIL})
    for width, height in WIDTHS:
        for name, entry in (("asked", asked), ("plain", plain)):
            m = probe(f"{pages}/e/{entry['id']}", FRAME_PROBE, f"e8-{name}", width, height)
            assert m["frame"] and m["beforeForm"] and not m["inDetails"], (width, name, m)
            assert m["caption"] == "Answer below.", (width, name, m)
            assert m["height"] >= 400, (width, name, m)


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
        m = probe(f"{pages}/e/{entry['id']}", MEDIA_PROBE, "e9-media", width, height)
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
