"""What reaches an open entry's page while he reads it, in React and in a real headless Chrome.

Another entry's change shows in the list and in Next, and touches nothing else. This entry's own change shows at
once on a page he only reads, and waits for his word once he has typed, used the agent's page or played a clip.
Each change here is made in the store, and the stream brings it. react_page.py serves the pages.

Skipped when Chrome, Node or the built app is missing."""
import shutil

import pytest

from agent_inbox import store
from page_probe import FIXTURES, ask
from react_page import DESKTOP, PHONE, WIDTHS, app, chrome, needs_the_app  # noqa: F401  (app and chrome are fixtures)

pytestmark = needs_the_app
CONTROL = {"type": "text"}
# Plays its clip as soon as it opens, like the guided pages.
PLAYS = '<video src="artifact:clip.mp4" muted loop playsinline style="width:160px"></video><script>document.querySelector("video").play();</script>'
STILL = "<button>Press me</button>"
FRAME = "const frame = await (await page.locator('iframe[title=\"Agent attachment\"]').elementHandle()).contentFrame()\n"
LIST = "const row = (name) => page.getByRole('navigation', { name: 'Inbox entries' }).getByRole('link', { name })\n"
TOAST = "const toast = page.getByRole('status').filter({ hasText: 'This page changed.' })\n"
CLIP = "const clip = () => frame.locator('video').evaluate(({ paused, currentTime }) => ({ paused, currentTime }))\n"
NEXT = "const next = () => page.locator('header').getByRole('link', { name: /^(Next|Finish)$/ }).getAttribute('href')\n"


@pytest.fixture
def clip(tmp_path):
    shutil.copy(FIXTURES / "clip.mp4", tmp_path / "clip.mp4")
    return str(tmp_path / "clip.mp4")


def _pause(page) -> dict:
    """Pauses the agent's clip once it has started by itself."""
    return page.run(FRAME + CLIP + """
        await frame.waitForFunction(() => document.querySelector('video').currentTime > 0.1)
        await frame.locator('video').evaluate((video) => video.pause())
        return clip()
    """)


@pytest.mark.parametrize("size", WIDTHS)
def test_another_entrys_change_leaves_a_paused_clip_alone(conn, app, clip, size):
    mine = ask(conn, {"title": "Mine", "html": PLAYS, "control": CONTROL}, [clip])
    gone, stays = (ask(conn, {"title": title, "control": CONTROL}) for title in ("Gone", "Stays"))
    with app.open(mine, size) as page:
        page.listens()
        before = _pause(page)
        stepped = page.run(NEXT + "return next()")
        store.withdraw(conn, gone["id"])
        m = page.run(FRAME + CLIP + NEXT + TOAST + """
            await page.locator(`header a[href*="${args.stays}"]`).waitFor()
            await page.waitForTimeout(400)
            return { after: await clip(), next: await next(), toast: await toast.count() }
        """, stays=stays["id"])
        assert before["paused"] and m["after"] == before, (before, m)  # still paused, on the same picture
        assert m["toast"] == 0, m  # nothing on this page changed
        assert stepped == f"/next/e/{gone['id']}" and m["next"] == f"/next/e/{stays['id']}", (stepped, m)


def test_another_entrys_change_shows_in_the_list_and_loads_nothing_again(conn, app):
    mine, other = (ask(conn, {"title": title, "html": STILL, "control": CONTROL}) for title in ("Mine", "Other"))
    with app.open(mine) as page:
        page.listens()
        page.run(LIST + "await row('Other').waitFor(); await page.evaluate(() => { window.same = true })")
        store.withdraw(conn, other["id"])
        assert page.run(LIST + TOAST + NEXT + """
            await row('Other').waitFor({ state: 'detached' })
            return { same: await page.evaluate(() => window.same), next: await next(), toast: await toast.count() }
        """) == {"same": True, "next": "/", "toast": 0}


def test_the_list_keeps_the_keyboards_place(conn, app):
    mine = ask(conn, {"title": "Mine", "control": CONTROL})
    gone, _ = (ask(conn, {"title": title, "control": CONTROL}) for title in ("Gone", "Stays"))
    with app.open(mine) as page:
        page.listens()
        page.run(LIST + "await row('Stays').focus()")
        store.withdraw(conn, gone["id"])
        assert page.run(LIST + """
            await row('Gone').waitFor({ state: 'detached' })
            return row('Stays').evaluate((link) => link === document.activeElement)
        """)


def test_its_own_change_shows_at_once_on_a_page_he_only_reads(conn, app):
    mine = ask(conn, {"title": "Mine", "html": STILL, "control": CONTROL})
    with app.open(mine) as page:
        page.listens()
        store.add_reply(conn, mine["id"], "Here is the end.")
        store.update_entry(conn, mine["id"], {"title": "Mine, in fewer words"})
        assert page.run(TOAST + """
            await page.getByText('Here is the end.').waitFor()
            await page.getByRole('heading', { level: 1, name: 'Mine, in fewer words' }).waitFor()
            return toast.count()
        """) == 0


@pytest.mark.parametrize("size", WIDTHS)
def test_its_own_change_waits_for_his_word_over_a_paused_clip(conn, app, clip, size):
    """The conversation catches up. The agent's page does not, even with a newer version of it."""
    mine = ask(conn, {"title": "Mine", "html": PLAYS, "control": CONTROL}, [clip])
    store.add_reply(conn, mine["id"], "First", html=PLAYS)
    with app.open(mine, size) as page:
        page.listens()
        page.run(FRAME + "await frame.locator('video').click()")
        before = _pause(page)
        src = page.run("return page.locator('iframe').getAttribute('src')")
        store.add_reply(conn, mine["id"], "The second one", html=PLAYS + "<p>Newer</p>")
        m = page.run(FRAME + CLIP + TOAST + """
            await page.getByText('The second one').waitFor()
            await toast.waitFor()
            await page.waitForTimeout(300)
            const after = { ...await clip(), src: await page.locator('iframe').getAttribute('src') }
            await toast.getByRole('button', { name: 'Reload' }).click()
            await page.frameLocator('iframe').getByText('Newer').waitFor()
            return { after, toast: await toast.count() }
        """)
        assert before["paused"] and m["after"] == {**before, "src": src}, (before, m)
        assert m["toast"] == 0, m


@pytest.mark.parametrize("used", [True, False])
def test_a_newer_page_of_the_agents_is_swapped_in_only_when_he_did_not_use_it(conn, app, used):
    """He typed, so his page stays. A frame he pressed stays too; one he never touched shows the newer page."""
    mine = ask(conn, {"title": "Mine", "html": STILL, "control": CONTROL})
    with app.open(mine) as page:
        page.listens()
        src = page.run("""
            await page.getByRole('textbox', { name: /answer/i }).fill('half an answer')
            if (args.used) await page.frameLocator('iframe').getByRole('button', { name: 'Press me' }).click()
            return page.locator('iframe').getAttribute('src')
        """, used=used)
        store.add_reply(conn, mine["id"], "Here is the newer one", html=STILL + "<p>Newer</p>")
        store.update_entry(conn, mine["id"], {"title": "Mine, in fewer words"})
        m = page.run(TOAST + """
            await page.getByText('Here is the newer one').waitFor()
            await toast.waitFor()
            const kept = { title: await page.getByRole('heading', { level: 1 }).innerText(), src: await page.locator('iframe').getAttribute('src') }
            await toast.getByRole('button', { name: 'Reload' }).click()
            await page.getByRole('heading', { level: 1, name: 'Mine, in fewer words' }).waitFor()
            return { ...kept, words: await page.getByRole('textbox', { name: /answer/i }).inputValue() }
        """)
        assert m["title"] == "Mine" and (m["src"] == src) is used, m
        # His words are his, also after he takes the newer page.
        assert m["words"] == "half an answer", m


def test_a_clip_played_in_the_text_holds_the_page(conn, app, clip):
    mine = ask(conn, {"title": "Mine", "digest": "![The clip](artifact:clip.mp4)", "control": CONTROL}, [clip])
    with app.open(mine) as page:
        page.listens()
        page.run("""
            const video = page.locator('main video')
            await video.evaluate(async (video) => { video.muted = true; await video.play(); video.pause(); video.same = true })
        """)
        store.update_entry(conn, mine["id"], {"digest": "Another text"})
        assert page.run(TOAST + """
            await toast.waitFor()
            return page.locator('main video').evaluate((video) => ({ same: video.same, paused: video.paused }))
        """) == {"same": True, "paused": True}


def test_a_press_inside_a_hosted_player_counts_as_using_the_agents_page(conn, app):
    """The press stays in the player's own frame. The focus it takes from this page is the sign."""
    mine = ask(conn, {"title": "Mine", "html": '<iframe srcdoc="<button>Play</button>"></iframe>', "control": CONTROL})
    with app.open(mine) as page:
        page.listens()
        src = page.run("""
            await page.frameLocator('iframe').frameLocator('iframe').getByRole('button', { name: 'Play' }).click()
            return page.locator('main iframe').getAttribute('src')
        """)
        store.add_reply(conn, mine["id"], "Newer", html=STILL)
        assert page.run(TOAST + "await toast.waitFor(); return page.locator('main iframe').getAttribute('src')") == src


def test_a_question_nobody_can_answer_any_more_says_so_under_his_words(conn, app):
    """The session behind it went away while he was writing."""
    mine = ask(conn, {"title": "Mine", "control": CONTROL})
    with app.open(mine, PHONE) as page:
        page.listens()
        page.run("await page.getByRole('textbox', { name: /answer/i }).fill('half an answer')")
        conn.execute("UPDATE entries SET delivery = delivery || '{\"reachability\": \"unreachable\"}' WHERE id = %s", (mine["id"],))
        store.update_entry(conn, mine["id"], {"summary": "It ended."})
        m = page.run(TOAST + """
            await toast.waitFor()
            const words = await page.getByRole('textbox', { name: /answer/i }).inputValue()
            await toast.getByRole('button', { name: 'Reload' }).click()
            await page.getByText(/can.t be answered/i).first().waitFor()
            return { words, form: await page.getByRole('button', { name: 'Send answer' }).count(), dismiss: await page.getByRole('button', { name: 'Dismiss' }).count() }
        """)
        assert m == {"words": "half an answer", "form": 0, "dismiss": 1}


def test_an_entry_deleted_under_him_says_so_and_offers_the_way_back(conn, app):
    mine, other = (ask(conn, {"title": title, "control": CONTROL}) for title in ("Mine", "Other"))
    with app.open(mine, errors=("404",)) as page:
        page.listens()
        conn.execute("DELETE FROM events WHERE entry_id = %s", (mine["id"],))
        conn.execute("DELETE FROM entries WHERE id = %s", (mine["id"],))
        store.withdraw(conn, other["id"])
        m = page.run("""
            await page.getByText(args.id).first().waitFor()
            await page.getByRole('heading', { level: 1, name: 'Mine' }).waitFor({ state: 'detached' })
            const back = page.getByRole('main').getByRole('link')
            return { heading: await page.getByRole('heading', { level: 1 }).innerText(), back: await back.getAttribute('href') }
        """, id=mine["id"])
        assert m["back"] == "/" and m["heading"], m
