"""The entry page's controls in a real headless Chrome at 390 px and 1280 px: Leave feedback, Ask follow up and the
comment field (agent-tools 0191 E-5, E-6, E-9).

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
