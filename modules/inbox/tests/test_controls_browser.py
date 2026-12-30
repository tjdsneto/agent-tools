"""The entry page's controls in a real headless Chrome at 390 px and 1280 px: Leave feedback, Ask follow up and the
comment field, and the thumbs on the summary (agent-tools 0191 E-5, E-6, E-9, E-10).

page_probe.py serves and loads the pages. Skipped when Chrome or Node is missing."""
import json

import pytest
from page_probe import WIDTHS, ask, needs_chrome, pages, probe

from agent_inbox import serve, store
from agent_inbox.validate import validate_request

pytestmark = needs_chrome
CHOICE = {"type": "choice", "options": [{"id": "a", "label": "Ship it"}, {"id": "b", "label": "Wait a day"}]}
CLICK = "const click = (el) => { const r = el.getBoundingClientRect(); if (!r.width) throw new Error('hidden'); el.click(); };"
STATE = """(() => ({
  text: document.querySelector("main").innerText, path: location.pathname,
  saved: document.querySelector(".review-saved")?.textContent ?? null,
}))()"""


def _entry(conn, case: str) -> dict:
    if case == "report":
        return store.create_entry(
            conn, "post", validate_request({"title": "The filters shipped", "summary": "Nothing to do."}, "post"),
            engine="claude", session_id="s-1",
        )
    entry = ask(conn, {"title": "Ship the new filters?", "summary": "The review passed.", "control": CHOICE})
    if case == "answered":
        store.answer(conn, entry["id"], "a", via="web")
    return entry


@pytest.mark.parametrize(("case", "menu"), [("open", ".improve-menu"), ("report", ".improve-menu"), ("answered", ".more-menu .menu")])
def test_leave_feedback_opens_the_review_and_saves_it(conn, pages, case, menu):
    """E-5: in the Improve menu, or in the "…" menu on an entry with no Improve control."""
    script = f"""(async () => {{
      {CLICK}
      const item = document.querySelector("[data-open-review]"), dialog = document.querySelector("dialog.review-dialog");
      const shown = () => item.checkVisibility({{ checkVisibilityCSS: true }});
      const hidden = !shown();
      click(document.querySelector({json.dumps(menu)} === ".improve-menu" ? ".improve-toggle" : ".more-menu summary"));
      await new Promise((r) => setTimeout(r, 50));
      const box = item.getBoundingClientRect();
      const out = {{
        hidden, buttons: [...document.querySelectorAll("button")].filter((b) => b.textContent.trim() === "Review").length,
        inMenu: !!item.closest({json.dumps(menu)}), label: item.textContent, height: box.height,
        fits: box.left >= 0 && box.right <= innerWidth,
      }};
      click(item);
      out.open = dialog.open;
      out.menuClosed = !shown();
      dialog.querySelector('input[name=verdict][value=mixed]').click();
      dialog.querySelector('textarea').value = "faltou a tela";
      click(dialog.querySelector('button[type=submit]'));
      return out;
    }})()"""
    for width, height in WIDTHS:
        entry = _entry(conn, case)
        m, after = probe(f"{pages}/e/{entry['id']}", script, f"e5-{case}", width, height, then=STATE)
        assert m["hidden"] and m["buttons"] == 0 and m["inMenu"] and m["label"] == "Leave feedback", (width, m)
        assert m["open"] and m["menuClosed"] and m["fits"] and m["height"] >= 44, (width, m)
        assert after["path"] == f"/e/{entry['id']}" and after["saved"] == "Última revisão: Mais ou menos — faltou a tela", (width, after)
        saved = store.get_entry(conn, entry["id"])
        assert saved["review"]["verdict"] == "mixed" and saved["thread"] == [], saved


FOLLOW = f"""(async () => {{
  {CLICK}
  const opener = document.querySelector("[data-open-follow]"), dialog = document.querySelector("dialog.follow-dialog");
  const row = [...opener.parentElement.querySelectorAll("button")].map((b) => b.textContent);
  const boxes = [...opener.parentElement.querySelectorAll("button")].map((b) => b.getBoundingClientRect());
  const out = {{
    row, oneLine: new Set(boxes.map((b) => b.top)).size === 1 && boxes.every((b) => b.height >= 44),
    wrapped: [...opener.parentElement.querySelectorAll("button")].filter((b) => {{
      const range = document.createRange(); range.selectNodeContents(b); return range.getClientRects().length > 1;
    }}).map((b) => b.textContent),
    fields: [...document.querySelectorAll("main textarea[name=text]")].filter((el) => el.getBoundingClientRect().width).length,
  }};
  const type = (text) => {{ const ta = dialog.querySelector("textarea"); ta.value = text; ta.dispatchEvent(new Event("input", {{ bubbles: true }})); }};
  click(opener);
  out.open = dialog.open; out.field = dialog.querySelector("textarea").tagName; out.focused = document.activeElement === dialog.querySelector("textarea");
  type("never sent");
  click(dialog.querySelector("[data-close-follow]"));
  out.closed = !dialog.open;
  await new Promise((r) => setTimeout(r, 300));
  out.threadAfterCancel = document.querySelectorAll(".thread .msg").length;
  click(opener);
  type("What about the tablet?\\nIs it the same row?");
  click(dialog.querySelector("button[type=submit]"));
  return out;
}})()"""


@pytest.mark.parametrize(("case", "row"), [
    ("open", ["More info", "Simplify", "Ask follow up"]), ("report", ["Ask follow up"]), ("answered", ["Ask follow up"]),
])
def test_ask_follow_up_sends_from_its_dialog(conn, pages, monkeypatch, case, row):
    """E-6."""
    dispatched = []
    monkeypatch.setattr(serve, "dispatch_entry", lambda conn, entry, *rest: dispatched.append(entry["id"] if isinstance(entry, dict) else entry))
    for width, height in WIDTHS:
        entry = _entry(conn, case)
        m, after = probe(f"{pages}/e/{entry['id']}", FOLLOW, f"e6-{case}", width, height, then=STATE)
        assert m["row"] == row and m["oneLine"] and m["wrapped"] == [] and m["fields"] == 0, (width, m)
        assert m["open"] and m["field"] == "TEXTAREA" and m["focused"], (width, m)
        assert m["closed"] and m["threadAfterCancel"] == 0, (width, m)
        assert after["path"] == f"/e/{entry['id']}" and "What about the tablet?\nIs it the same row?" in after["text"], (width, after)
        saved = store.get_entry(conn, entry["id"])
        assert [e["text"] for e in saved["thread"]] == ["What about the tablet?\nIs it the same row?"], saved["thread"]
        assert saved["state"] == {"open": "open", "report": "read", "answered": "answered"}[case], saved["state"]
        dispatched.clear()
        serve.sweep(conn)
        assert entry["id"] in dispatched, (case, dispatched)


def test_a_comment_of_several_lines_is_the_answer(conn, pages):
    """E-9."""
    script = f"""(async () => {{
      {CLICK}
      const field = document.querySelector("[name=comment]");
      const before = field.getBoundingClientRect().height;
      field.value = "Not yet.\\nThe row wraps on the tablet.\\nFix that first.";
      field.dispatchEvent(new Event("input", {{ bubbles: true }}));
      click(document.querySelector("input[name=value][value=other]"));
      const out = {{ tag: field.tagName, before, height: field.getBoundingClientRect().height, scrolls: field.scrollHeight > field.clientHeight + 1 }};
      click(document.querySelector("form[action*='/answer'] .send button"));
      return out;
    }})()"""
    for width, height in WIDTHS:
        entry = _entry(conn, "open")
        m, _ = probe(f"{pages}/e/{entry['id']}", script, "e9", width, height, then=STATE)
        assert m["tag"] == "TEXTAREA" and m["height"] > m["before"] and not m["scrolls"], (width, m)
        answer = store.get_entry(conn, entry["id"])["answer"]
        assert answer["value"] == "other" and answer["comment"] == "Not yet.\nThe row wraps on the tablet.\nFix that first.", answer


RATE = """(async () => {
  const button = (name) => document.querySelector(`.rate button[aria-label="${name}"]`);
  const states = () => [...document.querySelectorAll(".rate button")].map((b) => b.getAttribute("aria-pressed"));
  const text = [...document.querySelectorAll(".sum > p")].pop(), range = document.createRange();
  range.selectNodeContents(text);
  const over = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  const boxes = [...document.querySelectorAll(".rate button")].map((b) => b.getBoundingClientRect());
  const icons = [...document.querySelectorAll(".rate svg")].map((b) => b.getBoundingClientRect());
  const panel = document.querySelector(".sum").getBoundingClientRect();
  const out = {
    before: states(), sizes: boxes.map((b) => [b.width, b.height]),
    inside: boxes.every((b) => b.right <= panel.right && b.bottom <= panel.bottom),
    covers: [...range.getClientRects()].filter((line) => line.width > 1 && icons.some((i) => over(line, i))).length,
    sent: 0,
  };
  const press = %s, real = window.fetch;
  let settled = false;
  window.fetch = async (...args) => {
    out.sent++;
    try {
      const res = await real(...args);
      const outRes = %s ? new Response("<html>", { status: 502 }) : res;
      const origJson = outRes.json.bind(outRes);
      outRes.json = async () => { try { return await origJson(); } finally { setTimeout(() => { settled = true; }, 0); } };
      return outRes;
    } catch (err) {
      setTimeout(() => { settled = true; }, 0);
      throw err;
    }
  };
  if (press) {
    button(press).click();
    out.at_once = states();
    await until(() => settled);
  }
  out.after = states();
  const fail = document.querySelector(".rate-fail");
  out.fail = fail.hidden ? null : fail.textContent;
  setTimeout(() => location.reload(), 0);
  return out;
})()"""


@pytest.mark.parametrize("summary", ["The review passed.", "The review passed, and the only thing left is your word on how the row looks on a phone, as it wraps there. " * 2])
def test_the_thumbs_save_on_the_press_and_show_after_a_reload(conn, pages, summary):
    """E-10. `agt inbox get` prints store.get_entry, so summary_rating is read from it."""
    up, down, none = ["true", "false"], ["false", "true"], ["false", "false"]
    states = '[...document.querySelectorAll(".rate button")].map((b) => b.getAttribute("aria-pressed"))'
    for width, height in WIDTHS:
        entry = ask(conn, {"title": "Ship the new filters?", "summary": summary.strip(), "control": CHOICE})
        delivery = store.get_entry(conn, entry["id"])["delivery"]
        for press, before, after, stored in (
            ("Bad summary", none, down, "down"), ("Good summary", down, up, "up"), ("Good summary", up, none, None),
        ):
            m, reloaded = probe(f"{pages}/e/{entry['id']}", RATE % (json.dumps(press), "false"), "e10", width, height, then=states)
            assert m["before"] == before and m["at_once"] == m["after"] == reloaded == after and m["sent"] == 1, (width, press, m, reloaded)
            assert all(w >= 44 and h >= 44 for w, h in m["sizes"]) and m["inside"] and m["covers"] == 0 and m["fail"] is None, (width, m)
            assert store.get_entry(conn, entry["id"]).get("summary_rating") == stored
        saved = store.get_entry(conn, entry["id"])
        assert saved["state"] == "open" and saved["thread"] == [] and saved["delivery"] == delivery


def test_a_thumb_that_does_not_save_goes_back_and_says_so(conn, pages):
    entry = ask(conn, {"title": "Ship the new filters?", "summary": "The review passed.", "control": CHOICE})
    m, _ = probe(f"{pages}/e/{entry['id']}", RATE % ('"Bad summary"', "true"), "e10-fail", 390, 844, then="1")
    assert m["at_once"] == ["false", "true"] and m["after"] == ["false", "false"], m
    assert m["fail"] == "Your rating was not saved. Try again.", m
