"""What an entry's page shows, in React and in a real headless Chrome: the order of its parts, the one fold, the
agent's page, and its pictures, clips and files. react_page.py serves the pages.

Skipped when Chrome, Node or the built app is missing."""
import shutil

import pytest

from agent_inbox import store
from page_probe import FIXTURES, ask
from react_page import DESKTOP, PHONE, WIDTHS, app, chrome, needs_the_app  # noqa: F401  (app and chrome are fixtures)
from test_frame_top_browser import GUIDED
from test_images_browser import _png
from test_links_digest_browser import DIGEST, LINKS
from test_one_fold_browser import CONTEXT, DETAIL, SHOTS, SUMMARY, _shots

pytestmark = needs_the_app
APPROVE = {"type": "approve"}
TEXT = {"type": "text"}
CHOICE = {"type": "choice", "options": [{"id": "a", "label": "Ship it"}, {"id": "b", "label": "Wait a day"}]}
PAGE = "<h3>The filter row</h3><div style='height:420px;background:#e5e7eb'>the row</div>"
FRAME = "const box = page.locator('iframe[title=\"Agent attachment\"]'), frame = await (await box.elementHandle()).contentFrame()\n"
# The parts of the page, in the order they are in it, with where each one is.
PARTS = """
    const form = page.getByRole('button', { name: args.send ?? 'Send answer' })
    const parts = {
        title: page.getByRole('heading', { level: 1 }), links: page.getByRole('navigation', { name: 'Links' }), summary: page.getByText(args.summary).first(),
        digest: page.getByText(args.digest ?? 'no digest').first(), fold: page.locator('main summary'), frame: page.locator('main iframe'), send: form,
    }
    const order = []
    for (const [name, part] of Object.entries(parts)) {
        if (!(await part.count())) continue
        const box = await part.first().boundingBox()
        order.push({ name, top: box.y, bottom: box.y + box.height })
    }
"""


@pytest.mark.parametrize("size", WIDTHS)
def test_the_parts_come_in_the_order_he_needs_them(conn, app, monkeypatch, size):
    """Title, links with the source first, summary, digest, the fold, the agent's page, the answer. Only the fold is closed."""
    monkeypatch.delenv("INBOX_ANA_PANEL_URL", raising=False)
    source = {"kind": "ana-issue", "project": "am-videos", "id": "0465", "title": "The bang-motion test"}
    entry = ask(conn, {"title": "Publish the findings?", "summary": SUMMARY, "links": LINKS, "digest": DIGEST, "context": CONTEXT,
                       "detail": DETAIL, "html": PAGE, "source": source, "control": CHOICE})
    with app.open(entry, size) as page:
        m = page.run("await page.waitForFunction(() => document.querySelector('main iframe').offsetHeight > 0)\n" + PARTS + """
            const links = await page.locator('main nav a, main nav li > a').evaluateAll((links) => links.map((link) => {
                const { top, left, right, height } = link.getBoundingClientRect()
                return { text: link.innerText, top: Math.round(top), left, right, height }
            }))
            return { order, links, folds: await page.locator('main details').count(), open: await page.locator('main details').evaluate((fold) => fold.open),
                caption: await page.getByText('Answer below.').count() }
        """, summary=SUMMARY[:40], digest="Findings to publish")
        names = [part["name"] for part in sorted(m["order"], key=lambda part: part["top"])]
        assert names == ["title", "links", "summary", "digest", "fold", "frame", "send"], m
        assert m["folds"] == 1 and not m["open"] and m["caption"] == 1, m
        links = m["links"][:3]
        assert [text for link, word in zip(links, ("0465", "Vote the 20 pairs", "Watch the films")) for text in [link["text"]] if word in text] == [link["text"] for link in links], m
        for link, note in zip(links, (source["title"], *(link["note"] for link in LINKS))):
            assert note in link["text"] and link["height"] >= 44 and link["left"] >= 0 and link["right"] <= size[0], m
        # They stack on a phone and share a row on a desktop.
        assert len({link["top"] for link in links}) == (3 if size == PHONE else 1), m


@pytest.mark.parametrize("size", WIDTHS)
def test_one_fold_holds_the_background_and_each_picture_is_where_the_text_puts_it(conn, app, tmp_path, size):
    entry = ask(conn, {"title": "Ship the new filters?", "summary": SUMMARY, "context": CONTEXT, "detail": DETAIL, "html": PAGE, "control": APPROVE}, _shots(tmp_path))
    with app.open(entry, size) as page:
        m = page.run("""
            const fold = page.locator('main details'), summary = fold.locator('summary')
            const label = await summary.innerText(), height = (await summary.boundingBox()).height
            const said = await page.getByText(/Background|Reference only|Pictures and clips|Attached files/).count()
            await page.waitForFunction(() => document.querySelector('main iframe').offsetHeight >= 300)
            await summary.press('Enter')
            await page.waitForFunction(() => [...document.querySelectorAll('main img')].every((image) => image.complete && image.naturalWidth))
            return { label, height, said, ...await fold.evaluate((fold) => {
                const main = fold.closest('main'), images = [...main.querySelectorAll('img')]
                const inner = (box) => { const style = getComputedStyle(box); return box.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight) }
                const texts = [...fold.children].slice(1)
                const first = texts.at(-1).querySelector('p')
                return {
                    open: fold.open, texts: texts.map((text) => text.textContent.trim().slice(0, 40)),
                    images: images.map((image) => new URL(image.src).pathname.split('/').pop()), inFold: images.every((image) => fold.contains(image)),
                    text: { width: first.offsetWidth, column: inner(first.parentElement) }, pictures: images.map((image) => image.offsetWidth <= inner(texts.at(-1)) + 1),
                }
            }) }
        """)
        assert m["label"].strip() == "Remember the context" and m["height"] >= 44 and m["said"] == 0 and m["open"], m
        assert m["texts"] == [CONTEXT[:40], DETAIL[:40]], m
        assert sorted(m["images"]) == sorted(SHOTS) and m["inFold"] and all(m["pictures"]), m
        # The text takes the whole column.
        assert abs(m["text"]["width"] - m["text"]["column"]) <= 1, m


@pytest.mark.parametrize("size", WIDTHS)
def test_a_picture_the_agents_page_shows_is_not_shown_again(conn, app, tmp_path, size):
    page_of_it = "".join(f'<img src="artifact:{name}" style="width:100%">' for name in SHOTS)
    entry = ask(conn, {"title": "Which row is clearer?", "summary": SUMMARY, "html": page_of_it, "control": APPROVE}, _shots(tmp_path))
    with app.open(entry, size) as page:
        assert page.run("""
            await page.waitForFunction(() => document.querySelector('main iframe').offsetHeight >= 300)
            return page.locator('main img').count()
        """) == 0


def test_the_first_option_and_send_are_on_a_phones_first_screen(conn, app):
    """Even with a long detail. The recommended option leads."""
    control = {"type": "choice", "options": [
        {"id": "keep", "label": "Keep the current queue", "description": "Nothing changes."},
        {"id": "split", "label": "Split the queue by project", "description": "Each project drains on its own.", "recommended": True},
        {"id": "drop", "label": "Drop the queue", "description": "Run everything at once."},
    ]}
    entry = ask(conn, {"title": "Should the review queue split by project so one hand-back stops holding the rest?",
                       "summary": "A hand-back waiting on you holds every item behind it. Splitting by project lets the others drain.",
                       "detail": DETAIL, "control": control})
    with app.open(entry, PHONE) as page:
        m = page.see("""{
            const box = (el) => { const { top, bottom } = el.getBoundingClientRect(); return { top, bottom } }
            const option = document.querySelector('form label'), send = [...document.querySelectorAll('button')].find((button) => button.textContent === 'Send answer')
            return { bar: box(document.querySelector('header')), option: box(option), text: option.textContent, send: box(send), height: innerHeight }
        }""")
        assert m["text"].startswith("Split the queue by project"), m
        assert m["bar"]["bottom"] <= m["option"]["top"] and m["option"]["bottom"] <= m["send"]["top"] and m["send"]["bottom"] <= m["height"], m


@pytest.mark.parametrize("size", WIDTHS)
def test_clips_and_pictures_of_the_digest_show_in_it(conn, app, tmp_path, size):
    shutil.copy(FIXTURES / "clip.mp4", tmp_path / "q1.mp4")
    shutil.copy(FIXTURES / "seal.jpg", tmp_path / "seal.jpg")
    (tmp_path / "list.md").write_text("# Known defects\n\n- the entry is too fast\n- the seal lands late\n")
    digest = ("Q1. Is the entry too fast?\n\n![The entry, 7.4–7.8 s](artifact:q1.mp4)\n\nQ2. Does the seal land on the beat?\n\n"
              "![The seal](artifact:seal.jpg)\n\nThe defects found so far: [the list](artifact:list.md).")
    entry = ask(conn, {"title": "Two moments", "summary": "Two moments to judge.", "digest": digest, "control": CHOICE},
                [str(tmp_path / name) for name in ("q1.mp4", "seal.jpg", "list.md")])
    with app.open(entry, size) as page:
        m = page.run("""
            await page.waitForFunction(() => document.querySelector('main video').readyState >= 1 && document.querySelector('main img').complete)
            const media = await page.locator('main figure').evaluateAll((figures) => figures.map((figure) => {
                const what = figure.querySelector('video, img'), caption = figure.querySelector('figcaption')
                const send = [...document.querySelectorAll('button')].find((button) => button.textContent === 'Send answer')
                return {
                    caption: caption.textContent, under: caption.getBoundingClientRect().top >= what.getBoundingClientRect().bottom - 1,
                    full: Math.abs(what.getBoundingClientRect().width - figure.parentElement.clientWidth) <= 1, folded: Boolean(figure.closest('details')),
                    above: figure.getBoundingClientRect().bottom <= send.getBoundingClientRect().top,
                    natural: what.videoWidth ?? what.naturalWidth, controls: what.controls, inline: what.playsInline, preload: what.preload, error: what.error?.code,
                }
            }))
            await page.getByRole('link', { name: 'the list' }).click()
            const viewer = page.getByRole('dialog', { name: 'list.md' })
            await viewer.getByText('the seal lands late').waitFor()
            await page.keyboard.press('Escape')
            await viewer.waitFor({ state: 'detached' })
            return { media, frames: await page.locator('main iframe').count(), path: new URL(page.url()).pathname }
        """)
        video, image = m["media"]
        for one, caption in ((video, "The entry, 7.4–7.8 s"), (image, "The seal")):
            assert one["caption"] == caption and one["under"] and one["full"] and one["above"] and not one["folded"], m
        assert video["natural"] == 160 and video["controls"] and video["inline"] and video["preload"] == "metadata" and not video.get("error"), m
        assert image["natural"] == 640, m
        # The text draws every one, so there is no frame that repeats them.
        assert m["frames"] == 0 and m["path"] == page.path, m


def test_a_text_file_opens_over_the_page_from_the_text_and_from_the_agents_page(conn, app, tmp_path):
    (tmp_path / "notes.md").write_text("# Plan\n\n<script>window.__xss = 1;</script>\nLong_token_" + "x" * 120 + "\n")
    entry = ask(conn, {"title": "Approve rollout?", "summary": "Review [notes.md](artifact:notes.md) before approving.",
                       "html": '<a href="artifact:notes.md" style="display:inline-block;padding:12px">notes.md</a>', "control": CHOICE}, [str(tmp_path / "notes.md")])
    with app.open(entry, PHONE) as page:
        m = page.run("""
            await page.getByRole('textbox', { name: /Comment/ }).fill('draft comment')
            const viewer = page.getByRole('dialog', { name: 'notes.md' }), close = viewer.getByRole('button', { name: 'Close' })
            const seen = []
            for (const link of [page.getByRole('main').getByRole('link', { name: 'notes.md' }), page.frameLocator('main iframe').getByRole('link', { name: 'notes.md' })]) {
                await link.click()
                await viewer.getByText('# Plan').waitFor()
                const box = await viewer.boundingBox()
                seen.push({ script: await viewer.getByText('<script>window.__xss = 1;</script>').count(), left: box.x, right: box.x + box.width,
                    close: (await close.boundingBox()).height, ran: await page.evaluate(() => typeof window.__xss), pages: page.context().pages().length })
                await close.click()
                await viewer.waitFor({ state: 'detached' })
            }
            return { seen, words: await page.getByRole('textbox', { name: /Comment/ }).inputValue(), path: new URL(page.url()).pathname }
        """)
        for seen in m["seen"]:
            assert seen["script"] == 1 and seen["ran"] == "undefined" and seen["left"] >= 0 and seen["right"] <= PHONE[0], m
            assert round(seen["close"]) >= 44 and seen["pages"] == 1, m
        assert m["words"] == "draft comment" and m["path"] == page.path, m


@pytest.mark.parametrize("size", WIDTHS)
def test_files_nothing_places_show_open_and_a_frame_that_does_not_load_links_its_own(conn, app, tmp_path, size):
    for name in ("one.png", "two.png"):
        (tmp_path / name).write_bytes(_png(1200, 700, (37, 99, 235)))
    for name in ("clip.mp4", "loose.mp4"):
        shutil.copy(FIXTURES / "clip.mp4", tmp_path / name)
    entry = ask(conn, {"title": "Which of these defects are real?", "control": CHOICE,
                       "html": '<video src="artifact:clip.mp4" controls></video><img src="artifact:one.png">'},
                [str(tmp_path / name) for name in ("one.png", "clip.mp4", "two.png", "loose.mp4")])
    # A browser that blocks the sandboxed frame.
    with app.open(entry, size, errors=("ERR_FAILED",), block=f"**/h/{entry['id']}?v=*") as page:
        m = page.run("""
            const note = page.getByRole('status').filter({ hasText: 'The picture did not load.' })
            await page.waitForFunction(() => document.querySelector('main video').readyState >= 2 && document.querySelector('main img').complete)
            const early = await note.count()
            await note.waitFor()
            const send = await page.getByRole('button', { name: 'Send answer' }).boundingBox()
            const shown = []
            for (const name of ['loose.mp4', 'two.png']) {
                const label = page.getByText(name, { exact: true })
                shown.push({ name, times: await label.count(), above: (await label.boundingBox()).y < send.y })
            }
            const boxes = await page.locator('main video, main img').evaluateAll((all) => all.map((one) => { const { left, right, width } = one.getBoundingClientRect(); return { left, right, width } }))
            return { early, shown, boxes, folded: await page.locator('main details').count(), links: await note.getByRole('link').allInnerTexts(), height: await page.locator('main iframe').evaluate((frame) => frame.offsetHeight) }
        """)
        assert m["early"] == 0 and m["height"] == 0 and m["folded"] == 0, m
        assert m["links"] == ["Open it in a new tab", "clip.mp4", "one.png"], m
        assert m["shown"] == [{"name": name, "times": 1, "above": True} for name in ("loose.mp4", "two.png")], m
        assert len(m["boxes"]) == 2 and all(box["width"] > 0 and box["left"] >= 0 and box["right"] <= size[0] for box in m["boxes"]), m


def test_the_frame_is_as_tall_as_its_page_and_a_picture_opens_at_a_size_he_can_read(conn, app, tmp_path):
    for name in ("one.png", "two.png"):
        (tmp_path / name).write_bytes(_png(1280, 800, (22, 163, 74)))
    entry = ask(conn, {"title": "Two screenshots", "html": "{{artifact:one.png}}{{artifact:two.png}}", "control": CHOICE}, [str(tmp_path / name) for name in ("one.png", "two.png")])
    with app.open(entry, (1280, 800), query="?pane=0") as page:
        m = page.run(FRAME + """
            await frame.waitForFunction(() => [...document.images].every((image) => image.complete && image.naturalWidth))
            // The frame's own height, once two looks in a row give the same.
            const tall = async (was = 0) => {
                await page.evaluate(() => { window.tallBefore = 0 })
                await page.waitForFunction((was) => {
                    const now = document.querySelector('main iframe').offsetHeight
                    const same = now > 0 && now !== was && now === window.tallBefore
                    window.tallBefore = now
                    return same
                }, was, { polling: 300 })
                return { box: await box.evaluate((box) => box.offsetHeight), inside: await frame.evaluate(() => document.documentElement.scrollHeight) }
            }
            const wide = await tall()
            await page.setViewportSize({ width: 390, height: 844 })
            const narrow = await tall(wide.box)
            await frame.locator('img').first().click()
            const viewer = page.getByRole('dialog', { name: 'one.png' }), image = viewer.getByRole('img', { name: 'one.png' })
            await viewer.getByText('Actual size · tap to fit').waitFor()
            const own = { width: await image.evaluate((image) => image.offsetWidth), box: await viewer.boundingBox(), scrolls: await image.evaluate((image) => { const room = image.closest('dialog > div:last-child'); return room.scrollWidth > room.clientWidth }) }
            await image.click()
            await viewer.getByText('Fitted · tap for actual size').waitFor()
            const fitted = await image.evaluate((image) => image.offsetWidth)
            await page.keyboard.press('Escape')
            await viewer.waitFor({ state: 'detached' })
            await page.setViewportSize({ width: 1280, height: 800 })
            const wideAgain = await tall(narrow.box)
            await frame.locator('img').first().click()
            await viewer.getByText('Fitted · tap for actual size').waitFor()
            return { wide, narrow, own, fitted, wideAgain, desktop: await image.evaluate((image) => image.offsetWidth), note: await page.getByText('The picture did not load.').count(), link: await viewer.getByRole('link', { name: 'Open in new tab' }).getAttribute('href') }
        """)
        # What is left over inside is the margin under the last picture.
        for tall in (m["wide"], m["narrow"], m["wideAgain"]):
            assert 0 <= tall["inside"] - tall["box"] <= 16, m
        assert m["narrow"]["box"] < m["wide"]["box"] * 0.6 and abs(m["wideAgain"]["box"] - m["wide"]["box"]) <= 4 and m["note"] == 0, m
        # Its own size on a phone, in a window that fits the screen. A press fits it.
        assert m["own"]["width"] == 1280 and m["own"]["scrolls"] and m["own"]["box"]["x"] >= 0 and m["own"]["box"]["x"] + m["own"]["box"]["width"] <= 390, m
        assert m["fitted"] <= 390 and m["desktop"] < 1280, m
        assert f"/h/{entry['id']}/a/one.png" in m["link"], m


def _screens(first: int, then: int) -> str:
    """Two screens of these heights. Next goes to the second, Comment opens a field on it."""
    return f"""<div id="screen" style="height:{first}px">First</div><button id="next">Next</button><button id="comment">Comment</button>
<script>
const screen_ = document.getElementById("screen");
document.getElementById("next").addEventListener("click", () => {{ screen_.style.height = "{then}px"; parent.postMessage({{ inbox: "top" }}, "*"); }});
document.getElementById("comment").addEventListener("click", () => {{ screen_.style.height = "{then + 90}px"; }});
</script>"""


# gap: from the header's bottom edge to the frame's top edge. In place of a tap, which would scroll to its button first.
TOPS = FRAME + """
    const press = (id) => frame.evaluate((id) => document.getElementById(id).click(), id)
    const tall = (least) => page.waitForFunction((least) => document.querySelector('main iframe').offsetHeight >= least, least)
    const gap = () => page.evaluate(() => Math.round(document.querySelector('main iframe').getBoundingClientRect().top - document.querySelector('header').getBoundingClientRect().bottom))
"""


@pytest.mark.parametrize("size", [*WIDTHS, (900, 800)])
@pytest.mark.parametrize("first,then", [(1500, 1200), (120, 1600)])
def test_a_new_screen_of_the_agents_page_opens_at_its_top_under_the_bar(conn, app, first, then, size):
    entry = ask(conn, {"title": "Two screens", "html": _screens(first, then), "control": TEXT})
    with app.open(entry, size) as page:
        m = page.run(TOPS + """
            await tall(args.first)
            await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
            const before = await gap()
            await press('next')
            await page.waitForFunction((then) => Math.abs(document.querySelector('main iframe').offsetHeight - then) < 100, args.then)
            await page.waitForTimeout(200)
            return { before, after: await gap() }
        """, first=first, then=then)
        assert (m["before"] < 0 or first < size[1]) and 0 <= m["after"] <= 16, m


def test_the_page_stays_put_when_the_same_screen_grows_later_or_another_frame_asks(conn, app):
    entry = ask(conn, {"title": "A comment opens", "html": _screens(1500, 1200), "control": TEXT})
    with app.open(entry, PHONE) as page:
        m = page.run(TOPS + """
            await tall(1500)
            await press('next')
            await page.waitForFunction(() => document.querySelector('main iframe').offsetHeight < 1400)
            await page.waitForTimeout(700)
            await page.evaluate(() => scrollTo(0, 500))
            const before = await box.evaluate((box) => box.offsetHeight)
            await press('comment')
            await tall(before + 80)
            await page.waitForTimeout(200)
            const grown = await page.evaluate(() => scrollY)
            await page.evaluate(() => new Promise((resolve) => {
                const other = document.createElement('iframe')
                other.sandbox = 'allow-scripts'
                other.srcdoc = "<script>parent.postMessage({ inbox: 'top' }, '*')<" + '/script>'
                addEventListener('message', (event) => event.source === other.contentWindow && resolve())
                document.body.append(other)
                postMessage({ inbox: 'top' }, '*')
            }))
            await page.waitForTimeout(200)
            const asked = await page.evaluate(() => scrollY)
            await page.evaluate(() => document.body.lastElementChild.remove())
            return { grown, asked }
        """)
        assert m == {"grown": 500, "asked": 500}


@pytest.mark.parametrize("size", WIDTHS)
def test_the_guided_page_opens_each_screen_at_its_top(conn, app, tmp_path, size):
    """As Safari has it, where the page inside cannot scroll this one."""
    files = [tmp_path / name for name in ("shop.mp4", "ana.m4a", "bento.m4a")]
    for file in files:
        shutil.copy(FIXTURES / "clip.mp4", file)
    safari = "<script>Element.prototype.scrollIntoView = () => {};</script>\n"
    entry = ask(conn, {"title": "Guided", "html": safari + GUIDED.read_text(), "control": TEXT}, [str(file) for file in files])
    with app.open(entry, size) as page:
        gaps = page.run(TOPS + """
            await tall(200)
            const gaps = []
            for (let screen = 0; screen < 3; screen++) {
                await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
                await frame.evaluate(() => document.querySelector('#q .ans .main, #q .go').click())
                await page.waitForTimeout(600)
                gaps.push({ gap: await gap(), end: await page.evaluate(() => scrollY >= document.documentElement.scrollHeight - innerHeight - 1) })
            }
            return gaps
        """)
        # A short screen on a page that ends with it cannot come up further, and shows from its top.
        assert len(gaps) == 3 and all(0 <= at["gap"] and (at["gap"] <= 16 or at["end"]) for at in gaps), gaps


def test_a_press_in_the_agents_page_picks_an_option_and_nothing_else_can(conn, app):
    """It never sends. A newer page of the agent's comes in place, and his words stay."""
    spot = lambda choice, left: f'<div data-choice="{choice}" style="position:absolute;top:0;left:{left}px;width:100px;height:60px">{choice}</div>'  # noqa: E731
    control = {"type": "choice", "bridge": True, "options": [{"id": "a", "label": "The first"}, {"id": "b", "label": "The second"}]}
    entry = ask(conn, {"title": "Which one?", "html": spot("b", 0) + spot("zzz", 110) + spot("other", 220), "control": control})
    with app.open(entry, PHONE) as page:
        page.listens()
        m = page.run("""
            await page.evaluate(() => { window.same = true })
            await page.getByRole('textbox', { name: /Comment/ }).fill('half typed')
            const picked = () => page.getByRole('radio').evaluateAll((radios) => radios.filter((radio) => radio.checked).map((radio) => radio.closest('label').innerText))
            const seen = []
            await page.evaluate(() => new Promise((resolve) => {
                const other = document.createElement('iframe')
                other.sandbox = 'allow-scripts'
                other.srcdoc = "<script>parent.postMessage({ inbox: 'choice', value: 'b' }, '*')<" + '/script>'
                addEventListener('message', (event) => event.source === other.contentWindow && resolve())
                document.body.append(other)
                postMessage({ inbox: 'choice', value: 'b' }, '*')
            }))
            await page.waitForTimeout(100)
            seen.push(await picked())
            await page.evaluate(() => document.body.lastElementChild.remove())
            for (const choice of ['zzz', 'other', 'b']) {
                await page.frameLocator('main iframe').getByText(choice, { exact: true }).click()
                await page.waitForTimeout(100)
                seen.push(await picked())
            }
            return seen
        """)
        assert m[:3] == [[], [], []] and len(m[3]) == 1 and "The second" in m[3][0], m
        assert store.get_entry(conn, entry["id"])["state"] == "open"


def test_a_newer_page_of_the_agents_keeps_his_words_and_can_be_picked_from(conn, app):
    spot = '<div data-choice="{0}" style="width:100px;height:60px">{0}</div>'
    control = {"type": "choice", "bridge": True, "options": [{"id": "a", "label": "The first"}, {"id": "b", "label": "The second"}]}
    entry = ask(conn, {"title": "Which one?", "html": spot.format("b"), "control": control})
    with app.open(entry, PHONE) as page:
        page.listens()
        before = page.run("""
            await page.evaluate(() => { window.same = true })
            await page.getByRole('textbox', { name: /Comment/ }).fill('half typed')
            return page.locator('main iframe').getAttribute('src')
        """)
        reply = store.add_reply(conn, entry["id"], "Moved the choices", html=spot.format("a"))
        m = page.run("""
            await page.getByText('Moved the choices').waitFor()
            await page.frameLocator('main iframe').getByText('a', { exact: true }).click()
            await page.getByRole('radio', { name: /The first/, checked: true }).waitFor()
            return { src: await page.locator('main iframe').getAttribute('src'), words: await page.getByRole('textbox', { name: /Comment/ }).inputValue(), same: await page.evaluate(() => window.same) }
        """)
        assert before.endswith("?v=0") and m["src"].endswith(f"?v={reply['seq']}"), (before, m)
        assert m["words"] == "half typed" and m["same"], m
        assert store.get_entry(conn, entry["id"])["state"] == "open"
