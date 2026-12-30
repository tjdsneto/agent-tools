"""A framed page that shows a new screen asks the entry page to scroll back to its top.

iPhone Safari does not let a framed page on another origin scroll the page around it: scrollIntoView()
moves nothing, and the reader stays where the last screen's button was. Chrome does scroll, so the pages
here never call scrollIntoView, which is what Safari makes of a page that does.

Skipped when Chrome or Node is missing."""
import shutil
from pathlib import Path

import pytest
from page_probe import FIXTURES, WIDTHS, ask, needs_chrome, pages, probe  # noqa: F401  (pages is a fixture)

pytestmark = needs_chrome

CONTROL = {"type": "text"}
GUIDED = Path(__file__).parents[3] / "skills" / "inbox" / "inbox-craft" / "assets" / "guided-page.html"


def _screens(first: int, then: int) -> str:
    """Two screens of these heights. The entry page plays the reader: "next" is a tap on Next, "comment"
    opens a field on the same screen."""
    return f"""<div id="screen" style="height:{first}px">First</div>
<script>
addEventListener("message", (e) => {{
	const screen = document.getElementById("screen");
	if (e.data.test === "next") {{
		screen.style.height = "{then}px";
		parent.postMessage({{ inbox: "top" }}, "*");
	}}
	if (e.data.test === "comment") screen.style.height = "{then + 90}px";
}});
</script>"""


# gap: from the header's bottom edge to the frame's top edge.
HELPERS = """
	const frame = document.querySelector(".frame iframe"), bar = document.querySelector("header.bar");
	const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
	const height = async (px) => { for (let i = 0; i < 100 && Math.abs(frame.offsetHeight - px) > 4; i++) await sleep(50); };
	const say = (test) => frame.contentWindow.postMessage({ test }, "*");
	const gap = () => Math.round(frame.getBoundingClientRect().top - bar.getBoundingClientRect().bottom);
	const toEnd = () => scrollTo(0, document.documentElement.scrollHeight);
"""


@pytest.mark.parametrize("width,height", [*WIDTHS, (900, 800)])
@pytest.mark.parametrize("first,then", [(1500, 1200), (120, 1600)])
def test_a_new_screen_opens_at_its_top_under_the_header(conn, pages, width, height, first, then):
    e = ask(conn, {"title": "Two screens", "html": _screens(first, then), "control": CONTROL})
    seen = probe(f"{pages}/e/{e['id']}", f"""(async () => {{ {HELPERS}
	await height({first});
	toEnd();
	const before = gap();
	say("next");
	await height({then});
	await sleep(200);
	return {{ before, after: gap(), frame: frame.offsetHeight }};
}})()""", f"frame-top-{first}", width, height)
    assert abs(seen["frame"] - then) <= 4, seen
    assert seen["before"] < 0 or first < height, seen  # the reader was at the end of the first screen
    assert 0 <= seen["after"] <= 16, seen


def test_the_page_stays_put_when_the_same_screen_grows_later(conn, pages):
    e = ask(conn, {"title": "A comment opens", "html": _screens(1500, 1200), "control": CONTROL})
    seen = probe(f"{pages}/e/{e['id']}", f"""(async () => {{ {HELPERS}
	await height(1500);
	say("next");
	await height(1200);
	await sleep(700);
	scrollTo(0, 500);
	const before = scrollY;
	say("comment");
	await height(1290);
	await sleep(200);
	return {{ before, after: scrollY, frame: frame.offsetHeight }};
}})()""", "frame-top-comment", *WIDTHS[0])
    assert abs(seen["frame"] - 1290) <= 4, seen
    assert seen["after"] == seen["before"] == 500, seen


def test_only_this_entrys_frame_may_scroll_the_page(conn, pages):
    e = ask(conn, {"title": "Two screens", "html": _screens(1500, 1200), "control": CONTROL})
    seen = probe(f"{pages}/e/{e['id']}", f"""(async () => {{ {HELPERS}
	await height(1500);
	const other = document.createElement("iframe");
	other.sandbox = "allow-scripts";
	other.srcdoc = "<script>parent.postMessage({{ inbox: 'top' }}, '*')<" + "/script>";
	const heard = new Promise((resolve) => addEventListener("message", (e) => {{ if (e.source === other.contentWindow) resolve(); }}));
	document.body.append(other);
	scrollTo(0, 700);
	postMessage({{ inbox: "top" }}, "*");
	await heard;
	await sleep(200);
	return {{ y: scrollY }};
}})()""", "frame-top-other", *WIDTHS[0])
    assert seen["y"] == 700, seen


def test_a_page_that_only_calls_scroll_into_view_still_scrolls_where_the_browser_lets_it(conn, pages):
    html = """<p id="top" style="margin:0">Top</p><div style="height:1500px"></div>
<script>addEventListener("message", (e) => { if (e.data.test === "next") document.getElementById("top").scrollIntoView({ block: "start" }); });</script>"""
    e = ask(conn, {"title": "An older page", "html": html, "control": CONTROL})
    seen = probe(f"{pages}/e/{e['id']}", f"""(async () => {{ {HELPERS}
	await sleep(500);
	toEnd();
	say("next");
	await sleep(500);
	return {{ top: Math.round(frame.getBoundingClientRect().top), frame: frame.offsetHeight }};
}})()""", "frame-top-older", *WIDTHS[0])
    assert seen["frame"] > 1400, seen
    assert seen["top"] == 0, seen


@pytest.mark.parametrize("width,height", WIDTHS)
def test_the_guided_page_opens_each_screen_at_its_top_without_scroll_into_view(conn, pages, tmp_path, width, height):
    files = [tmp_path / name for name in ("shop.mp4", "ana.m4a", "bento.m4a")]
    for file in files:
        shutil.copy(FIXTURES / "clip.mp4", file)
    safari = "<script>Element.prototype.scrollIntoView = () => {};</script>\n"
    taps = """<script>addEventListener("message", (e) => {
	if (e.data.test === "tap") document.querySelector("#q .ans .main, #q .go").click();
});</script>"""
    e = ask(conn, {"title": "Guided", "html": safari + GUIDED.read_text() + taps, "control": CONTROL}, [str(file) for file in files])
    gaps = probe(f"{pages}/e/{e['id']}", f"""(async () => {{ {HELPERS}
	for (let i = 0; i < 100 && frame.offsetHeight < 200; i++) await sleep(50);
	const gaps = [];
	for (let screen = 0; screen < 3; screen++) {{
		toEnd();
		const before = gap();
		say("tap");
		await sleep(600);
		gaps.push([before, gap()]);
	}}
	return gaps;
}})()""", "frame-top-guided", width, height)
    assert len(gaps) == 3
    assert all(0 <= after <= 16 for _, after in gaps), gaps
