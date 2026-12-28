"""HTML for a change under review: the header on its entry, and the diff page's body.

web.py owns the page around it (head, bar, the answer form); this module draws only what comes
from changes.py, so the diff markup can be tested without a server."""
from __future__ import annotations

import html
import json
import os
from typing import Callable
from urllib.parse import quote, urlencode

from agent_inbox import changes

# The editor the "Open in …" button opens the worktree in: INBOX_IDE, cursor by default.
IDES = {"cursor": ("cursor", "Cursor"), "vscode": ("vscode", "VS Code")}
MINUS = "\u2212"
# Prose is written one paragraph to a line, so its lines wrap; code keeps its spacing and scrolls.
PROSE = (".md", ".markdown", ".txt", ".rst")


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _many(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def ide() -> tuple[str, str]:
    return IDES.get((os.environ.get("INBOX_IDE") or "cursor").strip().lower(), IDES["cursor"])


def open_link(path: str) -> str:
    scheme, name = ide()
    return f'<a class="btn" href="{esc(f"{scheme}://file{quote(path)}")}">Open in {esc(name)}</a>'


def _folder(change: dict) -> str:
    repo = (change.get("repo") or "").rstrip("/")
    return os.path.basename(repo) or repo


def gone_line(change: dict, summary: changes.Summary) -> str:
    if summary.base_missing:
        what = f"The target <code>{esc(change.get('base', ''))}</code>"
    else:
        what = f"The commit <code>{esc((change.get('head') or '')[:7])}</code>"
    return f'<p class="notice warn chg-gone">{what} is no longer in {esc(_folder(change))}, so the diff can\'t be shown.</p>'


def stats(summary: changes.Summary) -> str:
    return (
        f"{_many(len(summary.commits), 'commit')} · {_many(len(summary.files), 'file')} · "
        f'<span class="add-n">+{summary.added}</span> <span class="del-n">{MINUS}{summary.removed}</span>'
    )


def change_url(entry_id: str, commit: str | None = None) -> str:
    base = f"/e/{quote(entry_id)}/change"
    return f"{base}?{urlencode({'commit': commit})}" if commit else base


def header(entry_id: str, change: dict, summary: changes.Summary, *, view_link: bool = True) -> str:
    """The item, the branch and its target, the worktree with its Open button, and the size."""
    parts = []
    item = change.get("item") or {}
    if item:
        label = esc(f"{item['id']} · {item['title']}")
        if item.get("url"):
            label = f'<a href="{esc(item["url"])}" target="_blank" rel="noopener">{label}</a>'
        filed = f' <span class="chg-filed">· filed {esc(item["filed"])}</span>' if item.get("filed") else ""
        parts.append(f'<p class="chg-item">{label}{filed}</p>')
    parts.append(
        f'<p class="chg-branch"><code>{esc(change["branch"])}</code> → <code>{esc(summary.target or change["base"])}</code></p>'
    )
    tree = change.get("worktree")
    if tree:
        if os.path.isdir(tree):
            parts.append(f'<p class="chg-tree"><code>{esc(tree)}</code>{open_link(tree)}</p>')
        else:
            parts.append(f'<p class="chg-tree"><code>{esc(tree)}</code> <span class="chg-removed">(removed)</span></p>')
    if summary.missing or summary.base_missing:
        parts.append(gone_line(change, summary))
    else:
        parts.append(f'<p class="chg-stats">{stats(summary)}</p>')
        if view_link:
            parts.append(f'<p><a class="btn" href="{esc(change_url(entry_id))}">View changes</a></p>')
    return f'<section class="chg" aria-label="Change under review">{"".join(parts)}</section>'


# --- the diff --------------------------------------------------------------------------------


def _marked(text: str, marks: list[tuple[int, int]], tag: str) -> str:
    out, pos = [], 0
    for lo, hi in marks:
        out.append(esc(text[pos:lo]))
        out.append(f"<{tag}>{esc(text[lo:hi])}</{tag}>")
        pos = hi
    out.append(esc(text[pos:]))
    return "".join(out)


def _number(n: int | None, side: str, commenting: bool) -> str:
    if n is None:
        return ""
    if not commenting:
        return str(n)
    return f'<button type="button" class="lno" data-side="{side}" data-line="{n}" aria-label="Line {n}, {side}">{n}</button>'


def _row(line: changes.Line, commenting: bool) -> str:
    sign = {"del": MINUS, "add": "+", "ctx": " "}[line.kind]
    tag = "del" if line.kind == "del" else "ins"
    text = _marked(line.text, line.marks, tag)
    if line.noeol:
        text += '<span class="noeol"> (no newline at end of file)</span>'
    data = "".join(
        f' data-{side}="{n}"' for side, n in (("old", line.old), ("new", line.new)) if n is not None
    )
    return (
        f'<tr class="ln {line.kind}"{data}><td class="no">{_number(line.old, "old", commenting)}</td>'
        f'<td class="no">{_number(line.new, "new", commenting)}</td><td class="sg">{sign}</td>'
        f'<td class="tx">{text}</td></tr>'
    )


def _label(f: changes.FileDiff) -> str:
    if f.status == "renamed" or (f.status == "copied" and f.old_path):
        return f"{esc(f.old_path)} → {esc(f.new_path)}"
    if f.status in ("added", "deleted"):
        return f'{esc(f.path)} <span class="df-st">({f.status})</span>'
    return esc(f.path)


def _hunk_from_top(hunk: changes.Hunk) -> bool:
    first = next((ln for ln in hunk.lines), None)
    return first is not None and (first.old in (None, 1)) and (first.new in (None, 1))


def file_html(index: int, f: changes.FileDiff, *, commenting: bool, open_: bool = True) -> str:
    counts = f'<span class="df-n"><span class="add-n">+{f.added}</span> <span class="del-n">{MINUS}{f.removed}</span></span>'
    attrs = f' data-old-path="{esc(f.old_path or "")}" data-new-path="{esc(f.new_path or "")}"'
    head = f'<summary><code class="df-path">{_label(f)}</code>{counts}</summary>'
    if f.binary:
        body = '<p class="df-note">Binary file, not shown</p>'
    elif not f.hunks:
        body = '<p class="df-note">No line changes</p>'
    else:
        rows = ["<tbody>"]
        many = len(f.hunks) > 1
        for h_index, hunk in enumerate(f.hunks):
            if many or not _hunk_from_top(hunk):
                rows.append(f'<tr class="hk"><td colspan="4">{esc(hunk.header)}</td></tr>')
            for k, row in enumerate(changes.rows(hunk)):
                if isinstance(row, changes.Fold):
                    fold_id = f"fold-{index}-{h_index}-{k}"
                    rows.append(
                        '</tbody><tbody class="fold-at"><tr><td colspan="4">'
                        f'<button type="button" class="fold" data-fold="{fold_id}">Show {len(row.lines)} unchanged lines</button>'
                        f'</td></tr></tbody><tbody id="{fold_id}" hidden>'
                        + "".join(_row(ln, commenting) for ln in row.lines)
                        + "</tbody><tbody>"
                    )
                else:
                    rows.append(_row(row, commenting))
        rows.append("</tbody>")
        kind = "dt prose" if f.path.lower().endswith(PROSE) else "dt"
        body = f'<div class="df-code"><table class="{kind}">{"".join(rows)}</table></div>'
    opened = " open" if open_ else ""
    return f'<details class="df" id="f-{index}"{attrs}{opened}>{head}{body}</details>'


def _commits(entry_id: str, summary: changes.Summary, commit: str | None, ago: Callable[[object], str]) -> str:
    items = [
        f'<li class="{"on" if not commit else ""}"><a href="{esc(change_url(entry_id))}">All changes</a>'
        f'<span class="chg-ago">{_many(len(summary.files), "file")}</span></li>'
    ]
    for c in summary.commits:
        on = ' class="on"' if c.sha == commit else ""
        items.append(
            f'<li{on}><a href="{esc(change_url(entry_id, c.sha))}"><code>{esc(c.short)}</code> {esc(c.subject)}</a>'
            f'<span class="chg-ago">{esc(ago(c.when))}</span></li>'
        )
    return f'<h2 class="chg-h">Commits</h2><ol class="chg-commits">{"".join(items)}</ol>'


def _files(diff: changes.Diff) -> str:
    items = "".join(
        f'<li><a href="#f-{i}"><code>{_label(f)}</code></a>'
        f'<span class="add-n">+{f.added}</span> <span class="del-n">{MINUS}{f.removed}</span></li>'
        for i, f in enumerate(diff.files, 1)
    )
    return f'<h2 class="chg-h">{_many(len(diff.files), "file")} changed</h2><ul class="chg-files">{items}</ul>'


def comment_label(comment: dict) -> str:
    lines = str(comment["start"]) if comment["start"] == comment["end"] else f"{comment['start']}\u2013{comment['end']}"
    return f"{comment['path']}:{lines}"


def comment_href(entry_id: str, comment: dict) -> str:
    return change_url(entry_id, None if comment.get("whole") else comment["commit"]) + f"#c-{comment['id']}"


def comment_list(entry_id: str, comments: list[dict]) -> str:
    """The line comments above the answer buttons, each a link to its lines. The diff page's script
    redraws it after each save; the entry page shows it as drawn."""
    items = "".join(
        f'<li><a href="{esc(comment_href(entry_id, c))}"><code>{esc(comment_label(c))}</code></a> {esc(c["text"])}</li>'
        for c in comments
    )
    hidden = "" if comments else " hidden"
    return (
        f'<div class="cmt-block"{hidden}><p class="cmt-h">{_many(len(comments), "line comment")}</p>'
        f'<ul class="cmt-list" id="cmt-list">{items}</ul></div>'
    )


def body(
    entry: dict, summary: changes.Summary, diff: changes.Diff | None, *, commit: str | None,
    comments: list[dict], commenting: bool, ago: Callable[[object], str], answer_form: str,
) -> str:
    """The diff page: the header, the commits, the files and their diffs, then the answer."""
    change, entry_id = entry["change"], entry["id"]
    change = {**change, "base": summary.target or change["base"]}
    parts = [
        f'<h1 class="title">{esc(entry["title"])}</h1>',
        header(entry_id, change, summary, view_link=False),
    ]
    if summary.missing or summary.base_missing or diff is None:
        return "".join(parts) + answer_form
    if not summary.commits:
        parts.append('<p class="notice">No changes on this branch.</p>')
        return "".join(parts) + answer_form
    parts.append(_commits(entry_id, summary, commit, ago))
    if commit:
        picked = next((c for c in summary.commits if c.sha == commit), None)
        subject = f" · {esc(picked.subject)}" if picked else ""
        parts.append(f'<h2 class="chg-h chg-view">Commit <code>{esc(commit[:7])}</code>{subject}</h2>')
    else:
        parts.append(
            f'<h2 class="chg-h chg-view">All changes on <code>{esc(change["branch"])}</code> since <code>{esc(change["base"])}</code></h2>'
        )
    parts.append(_files(diff))
    big = diff.changed_lines > changes.BIG_DIFF_LINES
    parts.extend(file_html(i, f, commenting=commenting, open_=not big) for i, f in enumerate(diff.files, 1))
    if diff.cut:
        parts.append('<p class="notice warn">This diff is too big to show in full. The files after the last one shown are left out.</p>')
    if commenting:
        data = {
            "post": f"/e/{quote(entry_id)}/comments", "commit": commit or change["head"], "whole": not commit,
            "base": change_url(entry_id), "comments": comments,
        }
        parts.append(
            '<script type="application/json" id="chg-data">'
            + json.dumps(data).replace("</", "<\\/")
            + "</script>"
        )
    parts.append(answer_form)
    if commenting:
        parts.append(SCRIPT)
    else:
        parts.append(FOLD_SCRIPT)
    return "".join(parts)


FOLD_SCRIPT = """<script>
document.addEventListener("click", (e) => {
  const fold = e.target.closest("button.fold");
  if (!fold) return;
  const rows = document.getElementById(fold.dataset.fold);
  if (rows) rows.hidden = false;
  fold.closest("tbody").remove();
});
</script>"""

# Line comments: a tap on a line number selects it and opens a box under it; a second tap on the
# same file and side, or a shift-click, makes it a range. A saved comment is kept by the inbox
# (POST /e/<id>/comments) and drawn under its last line and in the list above the answer.
SCRIPT = """<script>
(() => {
const data = JSON.parse(document.getElementById("chg-data").textContent);
let sel = null;
const files = () => [...document.querySelectorAll("details.df")];
const pathFor = (file, side) => side === "old" ? file.dataset.oldPath : file.dataset.newPath;
const rowFor = (file, side, n) => file.querySelector(`tr.ln[data-${side}="${n}"]`);
const label = (c) => `${c.path}:${c.start === c.end ? c.start : c.start + "\\u2013" + c.end}`;
const inView = (c) => c.whole ? data.whole : (!data.whole && c.commit === data.commit);
const href = (c) => inView(c) ? `#c-${c.id}` : `${data.base}${c.whole ? "" : "?commit=" + encodeURIComponent(c.commit)}#c-${c.id}`;
function unfold(row) {
  const rows = row && row.closest("tbody[hidden]");
  if (!rows) return;
  rows.hidden = false;
  const at = rows.previousElementSibling;
  if (at && at.classList.contains("fold-at")) at.remove();
}
function below(row) {
  let at = row;
  while (at.nextElementSibling && at.nextElementSibling.classList.contains("cmt")) at = at.nextElementSibling;
  return at;
}
function mark() {
  document.querySelectorAll("tr.ln.sel").forEach((r) => r.classList.remove("sel"));
  if (!sel) return;
  for (let n = sel.start; n <= sel.end; n++) {
    const r = rowFor(sel.file, sel.side, n);
    if (r) r.classList.add("sel");
  }
}
function closeBox() { document.querySelectorAll("tr.cbox").forEach((r) => r.remove()); }
function openBox(text) {
  closeBox();
  mark();
  const end = rowFor(sel.file, sel.side, sel.end);
  if (!end) return;
  unfold(end);
  const at = label({ path: pathFor(sel.file, sel.side), start: sel.start, end: sel.end });
  const tr = document.createElement("tr");
  tr.className = "cbox";
  tr.innerHTML = '<td colspan="4"><div class="cbox-in"><p class="cbox-at"></p>'
    + '<textarea class="field" rows="3"></textarea><p class="cbox-err notice err" role="alert" hidden></p>'
    + '<div class="pair"><button type="button" class="btn primary" data-save>Save comment</button>'
    + '<button type="button" class="btn" data-cancel>Cancel</button></div></div></td>';
  tr.querySelector(".cbox-at").textContent = at;
  const box = tr.querySelector("textarea");
  box.value = text;
  box.setAttribute("aria-label", "Comment on " + at);
  below(end).after(tr);
  box.focus({ preventScroll: true });
}
function render() {
  document.querySelectorAll("tr.cmt").forEach((r) => r.remove());
  for (const c of data.comments) {
    if (!inView(c)) continue;
    const file = files().find((f) => pathFor(f, c.side) === c.path);
    const row = file && rowFor(file, c.side, c.end);
    if (!row) continue;
    unfold(row);
    const tr = document.createElement("tr");
    tr.className = "cmt";
    tr.id = "c-" + c.id;
    tr.dataset.id = c.id;
    tr.innerHTML = '<td colspan="4"><div class="cmt-in"><p class="cmt-at"></p><p class="cmt-tx"></p>'
      + '<div class="pair"><button type="button" class="btn" data-edit>Edit</button>'
      + '<button type="button" class="btn danger" data-del>Delete</button></div></div></td>';
    tr.querySelector(".cmt-at").textContent = label(c);
    tr.querySelector(".cmt-tx").textContent = c.text;
    below(row).after(tr);
  }
  const list = document.getElementById("cmt-list");
  if (!list) return;
  list.replaceChildren(...data.comments.map((c) => {
    const li = document.createElement("li"), a = document.createElement("a"), code = document.createElement("code");
    code.textContent = label(c);
    a.href = href(c);
    a.append(code);
    li.append(a, " " + c.text);
    return li;
  }));
  const block = list.closest(".cmt-block");
  block.hidden = !data.comments.length;
  block.querySelector(".cmt-h").textContent = data.comments.length + (data.comments.length === 1 ? " line comment" : " line comments");
}
async function send(fields) {
  const res = await fetch(data.post, { method: "POST", body: new URLSearchParams(fields), credentials: "same-origin" });
  const out = await res.json().catch(() => ({ error: "The inbox did not answer." }));
  if (!res.ok || out.error) throw new Error(out.error || "The comment was not saved.");
  data.comments = out.comments;
  render();
}
function pick(btn, extend) {
  const file = btn.closest("details.df"), side = btn.dataset.side, n = Number(btn.dataset.line);
  const box = document.querySelector("tr.cbox textarea");
  const blank = !box || !box.value.trim();
  if (sel && !sel.id && sel.file === file && sel.side === side && (extend || (blank && sel.start === sel.end))) {
    sel.start = Math.min(sel.anchor, n);
    sel.end = Math.max(sel.anchor, n);
  } else {
    sel = { file, side, start: n, end: n, anchor: n, id: null };
  }
  openBox(box && !blank ? box.value : "");
}
document.addEventListener("click", (e) => {
  const fold = e.target.closest("button.fold");
  if (fold) {
    const rows = document.getElementById(fold.dataset.fold);
    if (rows) rows.hidden = false;
    fold.closest("tbody").remove();
    return;
  }
  const no = e.target.closest("button.lno");
  if (no) { e.preventDefault(); pick(no, e.shiftKey); return; }
  if (e.target.closest("[data-cancel]")) { sel = null; closeBox(); mark(); return; }
  if (e.target.closest("[data-save]")) {
    const tr = e.target.closest("tr.cbox"), err = tr.querySelector(".cbox-err");
    const button = e.target.closest("[data-save]");
    button.disabled = true;
    send({
      action: "save", id: sel.id || "", path: pathFor(sel.file, sel.side), side: sel.side,
      start: sel.start, end: sel.end, commit: data.commit, whole: data.whole ? "1" : "0",
      text: tr.querySelector("textarea").value,
    }).then(() => { sel = null; closeBox(); mark(); }).catch((x) => {
      button.disabled = false;
      err.textContent = x.message;
      err.hidden = false;
    });
    return;
  }
  const card = e.target.closest("tr.cmt");
  if (!card) return;
  const c = data.comments.find((x) => String(x.id) === card.dataset.id);
  if (!c) return;
  if (e.target.closest("[data-edit]")) {
    const file = files().find((f) => pathFor(f, c.side) === c.path);
    sel = { file, side: c.side, start: c.start, end: c.end, anchor: c.start, id: c.id };
    openBox(c.text);
  } else if (e.target.closest("[data-del]")) {
    send({ action: "delete", id: c.id }).catch((x) => alert(x.message));
  }
});
render();
if (location.hash.startsWith("#c-")) {
  const to = document.getElementById(location.hash.slice(1));
  if (to) to.scrollIntoView({ block: "center" });
}
})();
</script>"""
