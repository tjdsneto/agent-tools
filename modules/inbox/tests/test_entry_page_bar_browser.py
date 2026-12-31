"""The bar over an entry's page, the list beside it, and going from one entry to another, in React and in a real
headless Chrome. react_page.py serves the pages.

Skipped when Chrome, Node or the built app is missing."""
from datetime import datetime, timezone

import pytest

from agent_inbox import reach, store, web
from agent_inbox.validate import validate_request
from change_fixture import make_change
from page_probe import ask
from react_page import DESKTOP, PHONE, WIDTHS, app, chrome, needs_the_app  # noqa: F401  (app and chrome are fixtures)

pytestmark = needs_the_app
TEXT = {"type": "text"}
CHOICE = {"type": "choice", "options": [{"id": "a", "label": "Ship it"}, {"id": "b", "label": "Wait a day"}]}
LONG = "/x/lindris-monorepo-backend-long-name"
LIST = "const list = page.getByRole('navigation', { name: 'Inbox entries' }), row = (name) => list.getByRole('link', { name })\n"
TITLE = "const title = (name) => page.getByRole('heading', { level: 1, name, exact: true })\n"


def _ask(conn, title: str, *, cwd="/x/agent-tools", session="s-1", **more) -> dict:
    return store.create_entry(conn, "ask", validate_request({"title": title, "control": TEXT, **more}, "ask"), engine="claude", session_id=session, cwd=cwd)


@pytest.mark.parametrize("width", (320, 375, 390, 480, 560, 640, 760, 1100, 1280))
def test_the_bar_fits_at_every_width(conn, app, width):
    """With a long project name beside a two-digit count, its worst case."""
    asks = [_ask(conn, f"Q{n}", cwd=LONG, session=f"s-{n}") for n in range(11)]
    store.create_entry(conn, "post", validate_request({"title": "An update"}, "post"), script="cron", cwd="/x/ana")
    with app.open(asks[0], (width, 844)) as page:
        m = page.run("""
            await page.locator('header').getByRole('link', { name: /^(Next|Finish)$/ }).waitFor()
            return page.evaluate(() => {
                const bar = document.querySelector('header'), box = (el) => { const { left, right, top, bottom, width, height } = el.getBoundingClientRect(); return { left, right, top, bottom, width, height } }
                const shown = [...bar.querySelectorAll('a, button, select')].filter((el) => el.checkVisibility() && el.offsetWidth).map((el) => ({ says: el.getAttribute('aria-label') ?? el.innerText.trim(), is: el.localName, tab: Boolean(el.closest('nav')), ...box(el) }))
                return { bar: box(bar), shown: shown.sort((a, b) => a.left - b.left), wide: innerWidth }
            })
        """)
        # Between a phone and a desktop the views have a line of their own.
        two = 760 <= width < 1100
        assert m["wide"] == width and m["bar"]["height"] <= (110 if two else 60), m
        # Nothing is cut off, and nothing covers what is next to it.
        assert all(one["left"] >= 0 and one["right"] <= width and one["top"] >= 0 and one["bottom"] <= m["bar"]["bottom"] and one["height"] >= 36 for one in m["shown"]), m
        for line in ([[one for one in m["shown"] if one["tab"] is tab] for tab in (True, False)] if two else [m["shown"]]):
            assert all(before["right"] <= after["left"] + 1 for before, after in zip(line, line[1:])), line
        picker = [one for one in m["shown"] if one["is"] == "select"]
        # A phone leaves the picker and the views to the feed.
        assert len(picker) == (width >= 480) and all(one["width"] >= 120 for one in picker), m
        tabs = [one["says"].split("\n")[0] for one in m["shown"] if one["tab"]]
        assert tabs == (["To answer", "Updates", "Runs", "Done"] if width >= 760 else []), m


@pytest.mark.parametrize("size", WIDTHS)
def test_going_to_the_next_entry_and_back_keeps_the_page_the_place_and_his_words(conn, app, size):
    first, second = _ask(conn, "The first one", summary="A line of it.\n\n" * 60), _ask(conn, "The second one")
    with app.open(first, size) as page:
        m = page.run(TITLE + """
            await page.evaluate(() => { window.same = true })
            await page.locator('header').getByRole('link', { name: 'Next' }).waitFor()
            await page.getByRole('textbox', { name: /answer/i }).fill('half an answer')
            await page.evaluate(() => scrollTo(0, 700))
            const left = await page.evaluate(() => scrollY)
            await page.evaluate(() => document.activeElement.blur())
            await page.keyboard.press('j')
            await title('The second one').waitFor()
            const next = await page.evaluate(() => ({ at: location.pathname, top: scrollY, tab: document.title, focus: document.activeElement.textContent }))
            await page.goBack()
            await title('The first one').waitFor()
            await page.waitForFunction((left) => scrollY === left, left)
            return { next, words: await page.getByRole('textbox', { name: /answer/i }).inputValue(), at: await page.evaluate(() => location.pathname), same: await page.evaluate(() => window.same) }
        """)
        assert m["next"] == {"at": f"/e/{second['id']}", "top": 0, "tab": "The second one", "focus": "The second one"}, m
        assert m["words"] == "half an answer" and m["at"] == page.path and m["same"], m


@pytest.mark.parametrize("size", WIDTHS)
def test_an_entry_opens_from_the_list_beside_or_over_the_page(conn, app, size):
    first, _, third = (_ask(conn, f"The {nth} one") for nth in ("first", "second", "third"))
    with app.open(first, size) as page:
        m = page.run(TITLE + LIST + """
            const button = page.getByRole('button', { name: 'List' })
            if (args.phone) await button.click()
            await row('The third one').click()
            await title('The third one').waitFor()
            const after = { at: new URL(page.url()).pathname, open: await button.getAttribute('aria-expanded'), current: args.phone ? null : await list.locator('[aria-current=page]').innerText() }
            // The keyboard opens and closes it too.
            await page.keyboard.press('l')
            const pressed = await button.getAttribute('aria-expanded')
            if (!args.phone) return { after, pressed }
            await page.keyboard.press('Escape')
            return { after, pressed, escaped: await button.getAttribute('aria-expanded') }
        """, phone=size == PHONE)
        if size == PHONE:
            assert m == {"after": {"at": f"/e/{third['id']}", "open": "false", "current": None}, "pressed": "true", "escaped": "false"}
        else:
            assert m == {"after": {"at": f"/e/{third['id']}", "open": "true", "current": "The third one"}, "pressed": "false"}


def test_a_row_shows_the_pointer_across_its_width_and_the_open_one_keeps_its_own(conn, app):
    mine, _ = _ask(conn, "Mine"), _ask(conn, "Other")
    with app.open(mine) as page:
        m = page.run(LIST + """
            const look = (name) => row(name).evaluate((link) => {
                const item = link.closest('li'), list = item.parentElement
                return { ground: getComputedStyle(item).backgroundColor, full: Math.abs(item.offsetWidth - list.offsetWidth) <= 1 }
            })
            await page.getByRole('heading', { level: 1 }).hover()
            const rest = { mine: await look('Mine'), other: await look('Other') }
            await row('Other').hover()
            const other = await look('Other')
            await row('Mine').hover()
            return { rest, other, mine: await look('Mine') }
        """)
        assert m["other"]["ground"] != m["rest"]["other"]["ground"] and m["mine"] == m["rest"]["mine"], m
        assert m["mine"]["ground"] not in (m["other"]["ground"], m["rest"]["other"]["ground"]) and m["mine"]["full"] and m["other"]["full"], m


@pytest.mark.parametrize("size", WIDTHS)
@pytest.mark.parametrize("secure", [True, False])
def test_an_id_copies_itself_in_the_header_and_in_the_list(conn, app, size, secure):
    """The Inbox is also opened at a plain http address, where the browser has no clipboard of its own."""
    mine, other = _ask(conn, "A long question title that wraps across two lines so the id beside it has to find its place"), _ask(conn, "Other")
    init = """
        window.copied = []
        if (args.secure) Object.defineProperty(navigator, 'clipboard', { value: { writeText: async (text) => { copied.push(text) } } })
        else {
            Object.defineProperty(navigator, 'clipboard', { value: undefined })
            document.execCommand = (command) => { copied.push(command === 'copy' && getSelection().toString() || document.activeElement.value); return true }
        }
    """.replace("args.secure", str(secure).lower())
    with app.open(mine, size, init=init) as page:
        m = page.run(LIST + """
            const seen = []
            const press = async (place, id) => {
                const button = place.getByRole('button', { name: `Copy ${id}` })
                await Promise.all([
                    page.getByRole('status').filter({ hasText: `${id} copied` }).first().waitFor({ state: 'attached' }),
                    button.click(),
                ])
                seen.push(await button.evaluate((button) => {
                    const { x, y, width, height } = button.getBoundingClientRect(), middle = x + width / 2
                    // The part that takes a press can be taller than what shows.
                    const hits = (at) => button.contains(document.elementFromPoint(middle, at))
                    let top = y + height / 2, bottom = top
                    while (hits(top - 1)) top--
                    while (hits(bottom + 1)) bottom++
                    return { right: x + width, hit: bottom - top + 1, font: getComputedStyle(button.firstElementChild).fontFamily }
                }))
            }
            await press(page.getByRole('main'), args.mine)
            if (args.phone) await page.getByRole('button', { name: 'List' }).click()
            await press(list, args.other)
            return { seen, copied: await page.evaluate(() => copied), at: new URL(page.url()).pathname, nested: await page.locator('a button, button button, a a').count() }
        """, mine=mine["id"], other=other["id"], phone=size == PHONE)
        assert m["copied"] == [mine["id"], other["id"]] and m["at"] == page.path and m["nested"] == 0, m
        assert all(one["right"] <= size[0] and one["hit"] >= 43 and "mono" in one["font"].lower() for one in m["seen"]), m


@pytest.mark.parametrize("size", WIDTHS)
def test_improve_starts_a_round_and_holds_a_second_one(conn, app, monkeypatch, size):
    monkeypatch.setattr("agent_inbox.improve.reach.resolve", lambda sid: None)
    monkeypatch.setattr("agent_inbox.improve.start_crafter", lambda entry_id, round_num, brief: {"round": round_num, "pid": 99999, "msg": "m", "out": "o", "err": "e", "started_at": "now"})
    monkeypatch.setattr("agent_inbox.improve.pid_alive", lambda pid: True)
    entry = ask(conn, {"title": "Approve a separate lease for production picks?", "summary": "Workers need to retain a pick between steps.", "control": CHOICE})
    with app.open(entry, size) as page:
        m = page.run("""
            const improve = page.getByRole('button', { name: 'Improve', exact: true }), more = page.getByRole('button', { name: 'More options' })
            const again = page.getByRole('button', { name: 'Improve with feedback…' }), review = page.getByRole('button', { name: 'Leave feedback' })
            const [main, toggle] = [await improve.boundingBox(), await more.boundingBox()]
            await more.click()
            const item = await again.boundingBox()
            await again.click()
            const dialog = page.getByRole('dialog', { name: 'Improve with feedback' }), box = await dialog.boundingBox()
            await dialog.getByRole('textbox').fill('Say what a pick is.')
            await dialog.getByRole('button', { name: 'Improve' }).click()
            await page.getByText('Improving… (round 1)').waitFor()
            await dialog.waitFor({ state: 'detached' })
            await more.click()
            return { main, toggle, item, box, off: [await improve.isDisabled(), await again.isDisabled()], on: [await more.isEnabled(), await review.isEnabled()] }
        """)
        assert m["main"]["y"] == m["toggle"]["y"] and m["main"]["x"] + m["main"]["width"] <= m["toggle"]["x"] + 1, m
        for box in (m["main"], m["toggle"], m["item"], m["box"]):
            assert box["x"] >= 0 and box["x"] + box["width"] <= size[0], m
        assert m["off"] == [True, True] and m["on"] == [True, True], m


def test_a_question_nobody_can_answer_has_no_improve_and_offers_dismiss_under_its_title(conn, app):
    entry, after = _ask(conn, "Nobody waits for this"), _ask(conn, "The next question")
    conn.execute("UPDATE entries SET delivery = %s WHERE id = %s", (store._jsonb({"reachability": "unreachable"}), entry["id"]))
    with app.open(entry, PHONE) as page:
        m = page.run(TITLE + """
            await page.locator('header').getByRole('link', { name: 'Next' }).waitFor()
            const main = page.getByRole('main'), dismiss = main.getByRole('button', { name: 'Dismiss' })
            const seen = { improve: await main.getByRole('button', { name: /Improve/ }).count(), ask: await main.getByRole('button', { name: 'Ask follow up' }).count(), send: await main.getByRole('button', { name: 'Send answer' }).count(), under: (await dismiss.boundingBox()).y }
            const heading = await page.getByRole('heading', { level: 1 }).boundingBox()
            await dismiss.click()
            await title('The next question').waitFor()
            return { ...seen, title: heading.y + heading.height }
        """)
        assert (m["improve"], m["ask"], m["send"]) == (0, 0, 0) and 0 < m["under"] - m["title"] < 200, m
    # Nobody waits, so it goes without asking him.
    assert store.get_entry(conn, entry["id"])["state"] == "withdrawn"


def test_a_filter_narrows_the_list_and_stays_out_of_the_way_back(conn, app):
    first, _ = _ask(conn, "The first one"), _ask(conn, "The second one")
    with app.open(first) as page:
        m = page.run(LIST + """
            await row('The second one').waitFor()
            await page.evaluate(() => { window.before = history.length })
            await page.getByRole('button', { name: /^Filters/ }).click()
            await page.getByRole('combobox', { name: 'Engine' }).selectOption('codex')
            await row('The second one').waitFor({ state: 'detached' })
            // The entry that is open stays in the list, whatever narrows it.
            await row('The first one').waitFor()
            return { added: await page.evaluate(() => history.length - before), query: new URL(page.url()).search }
        """)
        assert m == {"added": 0, "query": "?engine=codex"}


def test_opening_a_report_marks_it_read_and_opening_a_question_does_not(conn, app):
    question = _ask(conn, "A question")
    report = store.create_entry(conn, "post", validate_request({"title": "A report", "summary": "Nothing to do."}, "post"), engine="claude", session_id="s-1")
    with app.open(report) as page:
        page.run(LIST + "await row('A report').waitFor(); await list.getByText('Unread:').waitFor({ state: 'detached' })")
    assert store.get_entry(conn, report["id"])["state"] == "read"
    with app.open(question):
        pass
    assert store.get_entry(conn, question["id"])["state"] == "open"


def test_an_answer_with_no_network_stays_with_him_and_goes_when_it_is_back(conn, app):
    entry = _ask(conn, "Mine", control=CHOICE)
    with app.open(entry, PHONE, errors=("ERR_INTERNET_DISCONNECTED",)) as page:
        m = page.run("""
            await page.getByRole('radio', { name: 'Wait a day' }).check()
            await page.getByRole('textbox', { name: /Comment/ }).fill('The tablet first.')
            await page.context().setOffline(true)
            await page.getByRole('button', { name: 'Send answer' }).click()
            const said = await page.getByText(/It was not sent/).innerText()
            const kept = { picked: await page.getByRole('radio', { name: 'Wait a day' }).isChecked(), words: await page.getByRole('textbox', { name: /Comment/ }).inputValue() }
            await page.context().setOffline(false)
            await page.getByRole('button', { name: 'Send answer' }).click()
            await page.waitForURL((url) => url.pathname === '/')
            return { said, kept }
        """)
        assert m == {"said": "It was not sent: the Inbox did not reply. Try again.", "kept": {"picked": True, "words": "The tablet first."}}
    answer = store.get_entry(conn, entry["id"])["answer"]
    assert (answer["value"], answer["comment"]) == ("b", "The tablet first.")


@pytest.mark.parametrize("size", WIDTHS)
def test_comments_on_lines_of_a_change_go_with_the_request_for_changes(conn, app, tmp_path, size):
    """They are written on the Changes page and wait here. With them, no note is needed."""
    fx = make_change(tmp_path)
    entry = store.create_entry(conn, "ask", validate_request({"title": "Approve the change?", "control": {"type": "approve"}, "change": fx.field()}, "ask"), engine="claude", session_id="s-1")
    with app.open(entry, size) as page:
        ask = "const ask = page.getByRole('button', { name: 'Request changes' })\n"
        assert page.run(ask + "await ask.click(); await page.waitForTimeout(200); return new URL(page.url()).pathname") == page.path
        store.save_comment(conn, entry["id"], path="a.py", side="new", start=5, end=7, commit=fx.c2, whole=True, text="why this?")
        page.run(ask + """
            await page.reload()
            await page.getByText('why this?').waitFor()
            await ask.click()
            await page.waitForURL((url) => url.pathname === '/')
        """)
    answer = store.get_entry(conn, entry["id"])["answer"]
    assert answer["value"] == "revise" and answer["comment"] is None and [comment["text"] for comment in answer["comments"]] == ["why this?"], answer


def test_jumping_to_an_unlisted_report_places_it_in_the_list_before_marking_read(conn, app, monkeypatch):
    monkeypatch.setattr(web, "FEED_PAGE_SIZE", 2)
    topic = store._jsonb([{"id": "tp-1", "title": "React entry", "kind": "topic"}])
    reports = [
        store.create_entry(
            conn, "post", validate_request({"title": f"Report {n}", "summary": "Done."}, "post"),
            engine="claude", session_id="s-1",
        )
        for n in range(5)
    ]
    conn.execute("UPDATE entries SET topic_path = %s WHERE id = ANY(%s)", (topic, [r["id"] for r in reports]))
    # Oldest first: page 1 has reports[1..2] once reports[0] is read; reports[3..4] sit on page 2.
    with app.open(reports[0], query="?kind=post") as page:
        m = page.run(TITLE + LIST + """
            await page.locator('header').getByRole('link', { name: 'Next' }).waitFor()
            await page.getByRole('main').getByRole('link', { name: /Report 3/ }).click()
            await title('Report 3').waitFor()
            await row('Report 4').waitFor()
            await row('Report 3').getByText('Unread:').waitFor({ state: 'detached' })
            return {
                next: await page.locator('header').getByRole('link', { name: 'Next' }).getAttribute('href'),
                list: await list.getByRole('link').allInnerTexts(),
                at: new URL(page.url()).pathname,
            }
        """)
        assert m["at"] == f"/e/{reports[3]['id']}" and m["next"] == f"/e/{reports[4]['id']}?kind=post", m
        assert any("Report 4" in text for text in m["list"]), m
    assert store.get_entry(conn, reports[3]["id"])["state"] == "read"
