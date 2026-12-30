"""A store change never restarts a video under its reader.

Any change to any entry used to reload every open entry page, and a framed page that starts its own clip
started it again: a video he had paused played by itself. Now another entry's change only refreshes what
the page shows of the others (the list, Next, the counts), and this entry's own change offers the reload
once he has used the frame or played something.

Each change here is a real one: the page posts a dismiss or a follow-up, and the stream brings it back.
Skipped when Chrome or Node is missing."""
import shutil

import pytest
from page_probe import FIXTURES, WIDTHS, ask, needs_chrome, pages, probe  # noqa: F401  (pages is a fixture)

from agent_inbox import store, web

pytestmark = needs_chrome

CONTROL = {"type": "text"}
# The entry page plays the reader: "pause" is a press on Pause, "press" a tap anywhere else, and "state" asks
# how the clip is.
READER = """<script>
const video = document.querySelector("video");
addEventListener("message", (e) => {
	if (e.data.test === "pause") video.pause();
	if (e.data.test === "press") document.body.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
	if (e.data.test === "state") parent.postMessage({ test: "state", paused: video.paused, time: video.currentTime }, "*");
});
</script>"""
# Plays its clip as soon as it opens, like the guided pages.
PLAYS = '<video src="artifact:clip.mp4" muted loop playsinline></video>' + READER + "<script>video.play();</script>"
STILL = "<video></video>" + READER

HELPERS = """
	const frame = document.querySelector(".frame iframe"), toast = document.getElementById("stale");
	const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
	const until = async (test) => { for (let i = 0; i < 100; i++) { if (await test()) return true; await sleep(50); } return false; };
	const say = (test) => frame.contentWindow.postMessage({ test }, "*");
	const clip = () => new Promise((resolve) => {
		const heard = (e) => { if (e.data.test === "state") { removeEventListener("message", heard); resolve(e.data); } };
		addEventListener("message", heard);
		say("state");
	});
	const post = (path, body) => fetch(path, { method: "POST", body: new URLSearchParams(body || {}) });
	const listed = () => [...document.querySelectorAll("#inbox-pane b")].map((b) => b.textContent);
	const step = () => document.querySelector("a.step").getAttribute("href");
	const nexts = () => [...document.querySelectorAll("main [action], main [formaction]")]
		.map((el) => new URL(el.getAttribute("formaction") || el.getAttribute("action"), location.href).searchParams.get("next"));
	// The first message only says the stream is up; a change counts from there on.
	await until(() => open);
"""


@pytest.fixture
def clip(tmp_path):
    shutil.copy(FIXTURES / "clip.mp4", tmp_path / "clip.mp4")
    return str(tmp_path / "clip.mp4")


@pytest.mark.parametrize("width,height", WIDTHS)
def test_another_entrys_change_leaves_a_paused_video_alone(conn, pages, clip, width, height):
    mine = ask(conn, {"title": "Mine", "html": PLAYS, "control": CONTROL}, [clip])
    gone, stays = (ask(conn, {"title": title, "control": CONTROL}) for title in ("Gone", "Stays"))
    seen = probe(f"{pages}/e/{mine['id']}", f"""(async () => {{ {HELPERS}
	const played = await until(async () => (await clip()).time > 0.1);
	say("pause");
	const before = await clip(), names = listed(), stepped = step();
	await post("/e/{gone['id']}/dismiss");
	const refreshed = await until(() => !listed().includes("Gone"));
	await sleep(400);
	return {{ played, before, names, stepped, refreshed, after: await clip(), left: listed(), step: step(), nexts: nexts(), toast: !toast.hidden }};
}})()""", "live-other", width, height)
    assert seen["played"] and seen["before"]["paused"], seen
    assert seen["after"] == seen["before"], seen  # still paused, on the same frame
    assert seen["refreshed"] and sorted(seen["left"]) == ["Mine", "Stays"], seen
    assert not seen["toast"], seen  # nothing on this page changed
    assert seen["stepped"] == f"/e/{gone['id']}", seen
    assert seen["step"] == f"/e/{stays['id']}" and set(seen["nexts"]) == {stays["id"]}, seen


def test_another_entrys_change_does_not_reload_a_page_nobody_touched(conn, pages):
    mine = ask(conn, {"title": "Mine", "html": STILL, "control": CONTROL})
    other = ask(conn, {"title": "Other", "control": CONTROL})
    seen = probe(f"{pages}/e/{mine['id']}", f"""(async () => {{ {HELPERS}
	await post("/e/{other['id']}/dismiss");
	const refreshed = await until(() => !listed().includes("Other"));
	return {{ refreshed, step: step(), nexts: nexts(), toast: !toast.hidden }};
}})()""", "live-untouched", *WIDTHS[1])
    assert seen["refreshed"] and not seen["toast"], seen
    assert seen["step"] == "/" and set(seen["nexts"]) == {None}, seen


def test_the_list_keeps_the_keyboards_place(conn, pages):
    """A row that has the focus is not replaced under it."""
    mine = ask(conn, {"title": "Mine", "control": CONTROL})
    gone, _ = (ask(conn, {"title": title, "control": CONTROL}) for title in ("Gone", "Stays"))
    seen = probe(f"{pages}/e/{mine['id']}", f"""(async () => {{ {HELPERS}
	const row = [...document.querySelectorAll("#inbox-pane a.row")].find((a) => a.textContent.includes("Stays"));
	row.focus();
	const focused = document.activeElement === row, stepped = step();
	await post("/e/{gone['id']}/dismiss");
	const refreshed = await until(() => step() !== stepped);
	return {{ focused, refreshed, kept: document.activeElement === row }};
}})()""", "live-focus", *WIDTHS[1])
    assert seen == {"focused": True, "refreshed": True, "kept": True}


def test_its_own_change_offers_the_reload_over_a_paused_video(conn, pages, clip):
    """The conversation catches up; the frame does not, even with a newer page for it."""
    mine = ask(conn, {"title": "Mine", "html": PLAYS, "control": CONTROL}, [clip])
    store.add_reply(conn, mine["id"], "First", html=PLAYS)
    seen = probe(f"{pages}/e/{mine['id']}", f"""(async () => {{ {HELPERS}
	await until(async () => (await clip()).time > 0.1);
	say("pause");
	const before = await clip(), src = frame.getAttribute("src");
	await post("/e/{mine['id']}/followup", {{ text: "And the end?" }});
	const caught = await until(() => document.querySelector(".thread").textContent.includes("And the end?"));
	await sleep(300);
	return {{ before, after: await clip(), caught, toast: !toast.hidden, same: src === frame.getAttribute("src") }};
}})()""", "live-own", *WIDTHS[1])
    assert seen["before"]["paused"] and seen["after"] == seen["before"], seen
    assert seen["caught"] and seen["toast"] and seen["same"], seen


@pytest.mark.parametrize("used", [True, False])
def test_a_newer_picture_is_swapped_in_only_when_the_frame_is_not_in_use(conn, pages, monkeypatch, used):
    """He typed, so the page stays. A frame he pressed stays too; one he never touched shows the newer page."""
    mine = ask(conn, {"title": "Mine", "html": STILL, "control": CONTROL})
    other = ask(conn, {"title": "Other", "control": CONTROL})
    # The page cannot write an entry's html, so the agent's newer page is stored when the page dismisses the other.
    plain = web.InboxHandler._post_entry

    def post(handler, entry_id, *rest):
        if entry_id == other["id"]:
            store.add_reply(conn, mine["id"], "Here is the newer one", html=STILL + "<p>Newer</p>")
        return plain(handler, entry_id, *rest)

    monkeypatch.setattr(web.InboxHandler, "_post_entry", post)
    seen = probe(f"{pages}/e/{mine['id']}", f"""(async () => {{ {HELPERS}
	const src = frame.getAttribute("src");
	document.querySelector("form textarea").dispatchEvent(new Event("input", {{ bubbles: true }}));
	if ({str(used).lower()}) {{ say("press"); await clip(); }}
	await post("/e/{other['id']}/dismiss");
	const caught = await until(() => (document.querySelector(".thread") || {{ textContent: "" }}).textContent.includes("newer one"));
	return {{ caught, toast: !toast.hidden, swapped: src !== frame.getAttribute("src") }};
}})()""", f"live-swap-{used}", *WIDTHS[1])
    assert seen == {"caught": True, "toast": True, "swapped": not used}


def test_a_video_played_in_the_text_holds_the_page(conn, pages, clip):
    mine = ask(conn, {"title": "Mine", "digest": "![The clip](artifact:clip.mp4)", "control": CONTROL}, [clip])
    seen = probe(f"{pages}/e/{mine['id']}", f"""(async () => {{ {HELPERS}
	const video = document.querySelector("main video");
	video.muted = true;
	await video.play();
	video.pause();
	await post("/e/{mine['id']}/followup", {{ text: "And the end?" }});
	const offered = await until(() => !toast.hidden);
	return {{ offered, paused: video.paused, kept: document.contains(video) }};
}})()""", "live-inline", *WIDTHS[1])
    assert seen == {"offered": True, "paused": True, "kept": True}


def test_its_own_change_still_reloads_a_page_nobody_touched(conn, pages):
    mine = ask(conn, {"title": "Mine", "html": STILL, "control": CONTROL})
    _, after = probe(f"{pages}/e/{mine['id']}", f"""(async () => {{ {HELPERS}
	setTimeout(() => post("/e/{mine['id']}/followup", {{ text: "And the end?" }}), 50);
	return {{}};
}})()""", "live-reload", *WIDTHS[1], then="({ thread: document.querySelector('.thread').textContent.includes('And the end?') })")
    assert after == {"thread": True}


def test_a_press_inside_a_hosted_player_counts_as_using_the_frame(conn, pages):
    """The press stays in the player's own frame; the focus it takes from the entry page is the sign."""
    mine = ask(conn, {"title": "Mine", "html": '<iframe srcdoc="<button>Play</button>"></iframe>', "control": CONTROL})
    seen = probe(f"{pages}/e/{mine['id']}", f"""(async () => {{ {HELPERS}
	document.querySelector("a.step").focus();
	const before = frameUsed;
	frame.focus();
	await until(() => frameUsed);
	return {{ before, after: frameUsed }};
}})()""", "live-embed", *WIDTHS[1])
    assert seen == {"before": False, "after": True}
