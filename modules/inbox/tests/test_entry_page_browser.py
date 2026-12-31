"""An entry's page in React, in a real headless Chrome on a phone and on a desktop: what he reads, and what he
does with it. Each test names what it holds; react_page.py serves the pages.

Skipped when Chrome, Node or the built app is missing."""
import pytest

from agent_inbox import serve, store
from agent_inbox.validate import validate_request
from page_probe import ask
from react_page import PHONE, WIDTHS, app, chrome, needs_the_app  # noqa: F401  (app and chrome are fixtures)

pytestmark = needs_the_app
CHOICE = {"type": "choice", "options": [{"id": "a", "label": "Ship it"}, {"id": "b", "label": "Wait a day"}]}
TEXT = {"type": "text"}
CASES = ("open", "report", "answered")


def _entry(conn, case: str = "open", **more) -> dict:
    if case == "report":
        return store.create_entry(
            conn, "post", validate_request({"title": "The filters shipped", "summary": "Nothing to do.", **more}, "post"), engine="claude", session_id="s-1",
        )
    entry = ask(conn, {"title": "Ship the new filters?", "summary": "The review passed.", "control": CHOICE, **more})
    if case == "answered":
        store.answer(conn, entry["id"], "a", via="web")
    return entry


@pytest.mark.parametrize("size", WIDTHS)
@pytest.mark.parametrize("case", CASES)
def test_leave_feedback_is_in_a_menu_and_saves_the_review(conn, app, case, size):
    """In the Improve menu, or in the "…" menu on an entry with no Improve."""
    entry = _entry(conn, case)
    with app.open(entry, size) as page:
        m = page.run("""
            const item = page.getByRole('button', { name: 'Leave feedback' })
            const before = await item.count()
            await page.getByRole('button', { name: args.menu, exact: true }).click()
            const box = await item.boundingBox()
            await item.click()
            const dialog = page.getByRole('dialog')
            const menuClosed = (await item.count()) === 0
            await dialog.getByRole('radio', { name: 'Mais ou menos' }).check()
            await dialog.getByRole('textbox').fill('faltou a tela')
            await dialog.getByRole('button', { name: 'Salvar' }).click()
            await page.getByText('Última revisão: Mais ou menos — faltou a tela').waitFor()
            return { before, box, menuClosed, open: await dialog.count() }
        """, menu="More actions" if case == "answered" else "More options")
        assert m["before"] == 0 and m["menuClosed"] and m["open"] == 0, m
        assert round(m["box"]["height"]) >= 44 and m["box"]["x"] >= 0 and m["box"]["x"] + m["box"]["width"] <= size[0], m
    saved = store.get_entry(conn, entry["id"])
    assert saved["review"]["verdict"] == "mixed" and saved["thread"] == [], saved


@pytest.mark.parametrize("size", WIDTHS)
@pytest.mark.parametrize("case", CASES)
def test_ask_follow_up_sends_from_its_dialog(conn, app, monkeypatch, case, size):
    dispatched = []
    monkeypatch.setattr(serve, "dispatch_entry", lambda conn, entry, *rest: dispatched.append(entry["id"] if isinstance(entry, dict) else entry))
    entry, text = _entry(conn, case), "What about the tablet?\nIs it the same row?"
    with app.open(entry, size) as page:
        m = page.run("""
            const opener = page.getByRole('button', { name: 'Ask follow up' })
            const row = await opener.evaluate((button) => [...button.parentElement.children].map((one) => {
                const range = document.createRange()
                range.selectNodeContents(one)
                const { top, height } = one.getBoundingClientRect()
                return { text: one.textContent, top, height, lines: new Set([...range.getClientRects()].map((line) => Math.round(line.top))).size }
            }))
            await opener.click()
            const field = page.getByRole('dialog').getByRole('textbox')
            const focused = await field.evaluate((field) => field === document.activeElement)
            await field.fill('never sent')
            await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click()
            const closed = await page.getByRole('dialog').count()
            await page.waitForTimeout(200)
            const sent = await page.getByRole('heading', { name: 'Conversation' }).count()
            await opener.click()
            const kept = await field.inputValue()
            await field.fill(args.text)
            await page.getByRole('dialog').getByRole('button', { name: 'Send' }).click()
            await page.getByText('Is it the same row?').waitFor()
            await page.getByRole('dialog').waitFor({ state: 'detached' })
            return { row, focused, closed, sent, kept, path: new URL(page.url()).pathname }
        """, text=text)
        assert [one["text"] for one in m["row"]] == (["More info", "Simplify", "Ask follow up"] if case == "open" else ["Ask follow up"])
        assert len({one["top"] for one in m["row"]}) == 1 and all(one["height"] >= 44 and one["lines"] == 1 for one in m["row"]), m
        assert m["focused"] and m["closed"] == 0 and m["sent"] == 0 and m["kept"] == "never sent" and m["path"] == page.path, m
    saved = store.get_entry(conn, entry["id"])
    assert [event["text"] for event in saved["thread"]] == [text]
    assert saved["state"] == {"open": "open", "report": "read", "answered": "answered"}[case]
    dispatched.clear()
    serve.sweep(conn)
    assert entry["id"] in dispatched


@pytest.mark.parametrize("size", WIDTHS)
def test_a_comment_of_several_lines_is_the_answer(conn, app, size):
    entry, words = _entry(conn), "Not yet.\nThe row wraps on the tablet.\nFix that first.\nThen ask me again."
    with app.open(entry, size) as page:
        m = page.run("""
            const field = page.getByRole('textbox', { name: /Comment/ })
            const before = (await field.boundingBox()).height
            await field.fill(args.words)
            const grown = await field.evaluate((field) => ({ height: field.offsetHeight, scrolls: field.scrollHeight > field.clientHeight + 1 }))
            await page.getByRole('radio', { name: /Other/ }).check()
            await page.getByRole('button', { name: 'Send answer' }).click()
            await page.waitForURL((url) => url.pathname === '/')
            return { before, ...grown }
        """, words=words)
        assert m["height"] > m["before"] and not m["scrolls"], m
    answer = store.get_entry(conn, entry["id"])["answer"]
    assert answer["value"] == "other" and answer["comment"] == words


@pytest.mark.parametrize("size", WIDTHS)
@pytest.mark.parametrize("summary", ["The review passed.", "The review passed, and the only thing left is your word on how the row looks on a phone, as it wraps there. " * 2])
def test_the_thumbs_save_on_the_press_and_show_after_a_reload(conn, app, summary, size):
    entry = _entry(conn, summary=summary.strip())
    delivery = store.get_entry(conn, entry["id"])["delivery"]
    with app.open(entry, size) as page:
        boxes = page.run("""
            const thumbs = page.getByRole('button', { name: /^(Good|Bad) summary$/ })
            return thumbs.evaluateAll((thumbs) => {
                const text = [...document.querySelectorAll('main p')].find((p) => p.textContent.startsWith('The review passed'))
                const range = document.createRange()
                range.selectNodeContents(text)
                const over = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom
                const lines = [...range.getClientRects()].filter((line) => line.width > 1)
                return thumbs.map((thumb) => {
                    const icon = thumb.querySelector('svg').getBoundingClientRect()
                    return { width: thumb.offsetWidth, height: thumb.offsetHeight, covers: lines.some((line) => over(line, icon)) }
                })
            })
        """)
        assert len(boxes) == 2 and all(box["width"] >= 44 and box["height"] >= 44 and not box["covers"] for box in boxes), boxes
        for press, stored in (("Bad summary", "down"), ("Good summary", "up"), ("Good summary", None)):
            m = page.run("""
                const pressed = async () => Object.fromEntries(await page.getByRole('button', { name: /^(Good|Bad) summary$/ })
                    .evaluateAll((thumbs) => thumbs.map((thumb) => [thumb.getAttribute('aria-label') ?? thumb.textContent, thumb.getAttribute('aria-pressed')])))
                let sent = 0
                const count = (request) => { sent += request.method() === 'POST' }
                page.on('request', count)
                const saved = page.waitForResponse((response) => response.url().endsWith('/rating'))
                await page.getByRole('button', { name: args.press }).click()
                const once = await pressed()
                await saved
                page.off('request', count)
                await page.reload()
                await page.getByRole('button', { name: args.press }).waitFor()
                return { once, sent, after: await pressed() }
            """, press=press)
            shown = {"Good summary": str(stored == "up").lower(), "Bad summary": str(stored == "down").lower()}
            assert m == {"once": shown, "sent": 1, "after": shown}
            assert store.get_entry(conn, entry["id"]).get("summary_rating") == stored
    saved = store.get_entry(conn, entry["id"])
    assert saved["state"] == "open" and saved["thread"] == [] and saved["delivery"] == delivery


def test_a_thumb_that_does_not_save_goes_back_and_says_so(conn, app):
    with app.open(_entry(conn), PHONE, errors=("502",)) as page:
        assert page.run("""
            await page.route('**/rating', (route) => route.fulfill({ status: 502, body: '<html>' }))
            const thumb = page.getByRole('button', { name: 'Bad summary' })
            await thumb.click()
            await page.getByText(/Your rating was not saved/).waitFor()
            return thumb.getAttribute('aria-pressed')
        """) == "false"


@pytest.mark.parametrize("size", WIDTHS)
def test_dismiss_is_in_the_bar_menu_and_e_presses_it(conn, app, size):
    entry, after = _entry(conn), _entry(conn, title="The next question")
    with app.open(entry, size) as page:
        m = page.run("""
            const before = await page.getByRole('button', { name: /Dismiss/ }).count()
            await page.getByRole('button', { name: 'More actions' }).click()
            const box = await page.getByRole('button', { name: /Dismiss/ }).boundingBox()
            await page.keyboard.press('Escape')
            const asked = []
            page.on('dialog', (dialog) => { asked.push(dialog.message()); void (asked.length === 1 ? dialog.dismiss() : dialog.accept()) })
            await page.keyboard.press('e')
            const stayed = page.url()
            await page.keyboard.press('e')
            await page.getByRole('heading', { level: 1, name: /The next question/ }).waitFor()
            return { before, box, asked, stayed: new URL(stayed).pathname, at: new URL(page.url()).pathname }
        """)
        assert m["before"] == 0 and m["box"]["height"] >= 44 and m["box"]["x"] + m["box"]["width"] <= size[0], m
        # A question that waits is only withdrawn when he says so.
        assert m["asked"] == ["Withdraw this question? The agent stops waiting for an answer."] * 2 and m["stayed"] == page.path, m
        assert m["at"] == f"/e/{after['id']}"
    assert store.get_entry(conn, entry["id"])["state"] == "withdrawn"


@pytest.mark.parametrize("size", WIDTHS)
def test_the_header_says_once_who_asked_and_how_it_was_running(conn, app, size):
    """The ana commands sign as `autopilot` from anyone's chat. Beside "Attended", that is impossible."""
    said = {}
    for name, script, asker in (
        ("chat", "autopilot", {"attended": True}),
        ("run", "autopilot", {"attended": False, "run": "r1"}),
        ("agent", "autopilot", {"attended": False, "run": "r1", "agent": "shipper", "item": "0140"}),
        ("headless", "nightly", {"attended": False}),
    ):
        req = validate_request({"title": "The filters shipped", "summary": "Nothing to do."}, "post")
        entry = store.create_entry(conn, "post", req, script=script, cwd="/x/demo", asker_identity=asker)
        with app.open(entry, size) as page:
            said[name] = page.run("""
                const header = page.locator('main header').filter({ has: page.getByRole('heading', { level: 1 }) })
                const chip = header.getByRole('img', { name: /attended|autopilot/i })
                return [await chip.getAttribute('aria-label'), (await header.innerText()).match(/autopilot|nightly|shipper/gi)]
            """)
    assert said == {
        "chat": ["Attended", None], "run": ["autopilot", ["autopilot"]], "agent": ["shipper, Autopilot. Item 0140", ["shipper"]],
        "headless": ["nightly, Unattended", ["nightly"]],
    }
