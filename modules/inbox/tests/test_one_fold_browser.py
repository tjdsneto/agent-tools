"""An entry page has one fold, its media where the question puts it, and text at the column's width, in a real
headless Chrome at 390 px and 1280 px (agent-tools 0191 E-1, E-2, E-4).

page_probe.py serves and loads the pages. Skipped when Chrome or Node is missing."""
import shutil

from page_probe import FIXTURES, WIDTHS, ask, needs_chrome, pages, probe

pytestmark = needs_chrome
APPROVE = {"type": "approve"}
SUMMARY = (
    "The filters on the list page are ready to ship. They passed the review, and the only thing left is your "
    "word on how they look on a phone, because the row wraps onto two lines there."
)
CONTEXT = " ".join(["The list page had one long row of filters, and picking one reloaded the page."] * 22)
SHOTS = ("before.jpg", "after.jpg", "phone.jpg")
DETAIL = "\n\n".join(
    " ".join([f"Step {n}: the row was measured at three widths, and each filter kept its own label."] * 7)
    + (f"\n\n![Step {n}](artifact:{SHOTS[n // 4]})" if n in (1, 5, 9) else "")
    for n in range(1, 14)
)
PAGE = "<h3>The filter row</h3><div style='height:300px;background:#e5e7eb'>the row</div>"

FOLD_PROBE = """(async () => {
  const main = document.querySelector("main"), form = main.querySelector('form[action*="/answer"]');
  const before = (a, b) => !!(a && b && (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING));
  const frame = main.querySelector(".frame iframe");
  for (let i = 0; i < 40 && frame && frame.getBoundingClientRect().height === 0; i++) await new Promise((r) => setTimeout(r, 100));
  const folds = [...main.querySelectorAll("details")], fold = folds[0];
  const wasOpen = fold.open;
  const text = main.innerText;
  const out = {
    folds: folds.length, nested: main.querySelectorAll("details details").length, wasOpen,
    label: fold.querySelector("summary").textContent, layers: [...fold.children].slice(1).map((el) => el.textContent.trim().slice(0, 40)),
    aboveAnswer: before(fold, form), closedHeight: document.documentElement.scrollHeight,
    frame: frame ? { above: before(frame, form), folded: !!frame.closest("details"), height: frame.getBoundingClientRect().height } : null,
    said: ["Background", "Reference only", "Pictures and clips", "Attached files"].filter((word) => text.includes(word)),
  };
  fold.open = true;
  const imgs = [...main.querySelectorAll("img")].filter((im) => !im.closest("dialog"));
  for (let i = 0; i < 50 && !imgs.every((im) => im.complete && im.naturalWidth); i++) await new Promise((r) => setTimeout(r, 100));
  out.images = imgs.map((im) => new URL(im.src).pathname.split("/").pop());
  out.lists = main.querySelectorAll(".gallery, .attachments, .unplaced").length;
  const width = (el) => { const s = getComputedStyle(el), r = el.getBoundingClientRect(); return { max: s.maxWidth, width: r.width }; };
  const inner = (el) => { const s = getComputedStyle(el); return el.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight); };
  const sum = main.querySelector(".md.sum"), detail = fold.querySelector(".md:last-child");
  out.text = [sum, detail].map((box) => ({ ...width(box.querySelector("p")), column: inner(box) }));
  out.pictures = imgs.filter((im) => detail.contains(im)).map((im) => ({ ...width(im), column: inner(detail) }));
  out.vw = innerWidth; out.sw = document.documentElement.scrollWidth;
  return out;
})()"""


def _shots(tmp_path) -> list[str]:
    for name in SHOTS:
        shutil.copy(FIXTURES / "seal.jpg", tmp_path / name)
    return [str(tmp_path / name) for name in SHOTS]


def test_one_fold_and_each_picture_where_the_text_puts_it(conn, pages, tmp_path):
    """E-1, E-2 and E-4 on a long question: a 300-word context, a 1,300-word detail that places three images, an html page."""
    assert len(CONTEXT.split()) >= 300 and len(DETAIL.split()) >= 1300
    entry = ask(conn, {"title": "Ship the new filters?", "summary": SUMMARY, "context": CONTEXT, "detail": DETAIL,
                       "html": PAGE, "control": APPROVE}, _shots(tmp_path))
    for width, height in WIDTHS:
        m = probe(f"{pages}/e/{entry['id']}", FOLD_PROBE, "e1-long", width, height)
        assert m["folds"] == 1 and m["nested"] == 0 and m["label"] == "Remember the context", (width, m)
        assert m["layers"] == [CONTEXT[:40], DETAIL[:40]], (width, m)
        assert m["aboveAnswer"] and not m["wasOpen"], (width, m)
        assert m["frame"]["above"] and not m["frame"]["folded"] and m["frame"]["height"] >= 300, (width, m)
        assert m["said"] == [] and m["lists"] == 0, (width, m)
        assert sorted(m["images"]) == sorted(SHOTS), (width, m)
        # E-4: no cap, the whole column; a picture still fits it.
        for text in m["text"]:
            assert text["max"] == "none" and abs(text["width"] - text["column"]) <= 1, (width, m)
        assert len(m["pictures"]) == 3 and all(p["width"] <= p["column"] + 1 for p in m["pictures"]), (width, m)
        assert m["sw"] <= m["vw"], (width, m)


def test_a_short_context_is_in_the_same_fold(conn, pages):
    """E-1: a 40-word context and no detail."""
    context = " ".join(CONTEXT.split()[:40])
    entry = ask(conn, {"title": "Ship the new filters?", "summary": SUMMARY, "context": context, "control": APPROVE})
    for width, height in WIDTHS:
        m = probe(f"{pages}/e/{entry['id']}", FOLD_PROBE, "e1-short", width, height)
        assert m["folds"] == 1 and m["label"] == "Remember the context" and m["layers"] == [context[:40]], (width, m)
        assert m["aboveAnswer"] and m["frame"] is None and m["said"] == [], (width, m)


def test_a_picture_the_html_page_shows_is_not_shown_again(conn, pages, tmp_path):
    """E-2: the html page uses every attached image, so the entry page draws none of them."""
    page = "".join(f'<img src="artifact:{name}" style="width:100%">' for name in SHOTS)
    entry = ask(conn, {"title": "Which row is clearer?", "summary": SUMMARY, "context": CONTEXT, "html": page,
                       "control": APPROVE}, _shots(tmp_path))
    for width, height in WIDTHS:
        m = probe(f"{pages}/e/{entry['id']}", FOLD_PROBE, "e2-html", width, height)
        assert m["images"] == [] and m["lists"] == 0 and m["said"] == [], (width, m)
        assert m["frame"]["above"] and not m["frame"]["folded"] and m["frame"]["height"] >= 300, (width, m)
