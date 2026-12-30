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


def open_url(path: str) -> str:
    return f"{ide()[0]}://file{quote(path)}"


def open_link(path: str) -> str:
    return f'<a class="btn" href="{esc(open_url(path))}">Open in {esc(ide()[1])}</a>'


def _folder(change: dict) -> str:
    repo = (change.get("repo") or "").rstrip("/")
    return os.path.basename(repo) or repo


def gone(change: dict, summary: changes.Summary) -> dict | None:
    """What the repository no longer has, so the diff can't be shown: the target or the tested commit."""
    if summary.base_missing:
        return {"what": "target", "name": change.get("base", ""), "repo": _folder(change)}
    if summary.missing:
        return {"what": "commit", "name": (change.get("head") or "")[:7], "repo": _folder(change)}
    return None


def gone_line(change: dict, summary: changes.Summary) -> str:
    lost = gone(change, summary)
    if lost is None:
        return ""
    return (
        f'<p class="notice warn chg-gone">The {lost["what"]} <code>{esc(lost["name"])}</code> is no longer in '
        f"{esc(lost['repo'])}, so the diff can't be shown.</p>"
    )


def stats(summary: changes.Summary) -> str:
    return (
        f"{_many(len(summary.commits), 'commit')} · {_many(len(summary.files), 'file')} · "
        f'<span class="add-n">+{summary.added}</span> <span class="del-n">{MINUS}{summary.removed}</span>'
    )


def change_url(entry_id: str, commit: str | None = None, keep: dict | None = None) -> str:
    """The Changes tab, or one commit on it. keep is the list's view (web._view), so the pane and Next stay in it."""
    query = {**(keep or {}), **({"commit": commit} if commit else {})}
    base = f"/e/{quote(entry_id)}/change"
    return f"{base}?{urlencode(query)}" if query else base


def commits_url(entry_id: str, keep: dict | None = None) -> str:
    """The Commits tab. keep is the list's view, as for change_url."""
    base = f"/e/{quote(entry_id)}/commits"
    return f"{base}?{urlencode(keep)}" if keep else base


def target_name(change: dict, summary: changes.Summary) -> str:
    """The branch the change is read against: the default branch once its own target is deleted."""
    return summary.target or change["base"]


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
        f'<p class="chg-branch"><code>{esc(change["branch"])}</code> → <code>{esc(target_name(change, summary))}</code></p>'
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


def _cells(line: changes.Line | None, side: str, commenting: bool) -> str:
    """One side of a side-by-side row: its number, sign and text, or empty cells where it has no line."""
    cls = "o" if side == "old" else "n"
    if line is None:
        return f'<td class="no {cls} nil"></td><td class="sg {cls} nil"></td><td class="tx {cls} nil"></td>'
    n = line.old if side == "old" else line.new
    kind = line.kind
    sign = {"del": MINUS, "add": "+", "ctx": " "}[kind]
    text = _marked(line.text, line.marks, "del" if kind == "del" else "ins")
    if line.noeol:
        text += '<span class="noeol"> (no newline at end of file)</span>'
    return (
        f'<td class="no {cls} {kind}">{_number(n, side, commenting)}</td><td class="sg {cls} {kind}">{sign}</td>'
        f'<td class="tx {cls} {kind}">{text}</td>'
    )


def _split_row(old: changes.Line | None, new: changes.Line | None, commenting: bool) -> str:
    data = ""
    if old is not None and old.old is not None:
        data += f' data-old="{old.old}"'
    if new is not None and new.new is not None:
        data += f' data-new="{new.new}"'
    return f'<tr class="ln sp"{data}>{_cells(old, "old", commenting)}{_cells(new, "new", commenting)}</tr>'


def split_rows(lines: list[changes.Line], commenting: bool) -> list[str]:
    """Side-by-side rows: a context line on both sides; a run of removed lines faces the added lines
    that follow it, one to one, with empty cells where one side has more."""
    rows: list[str] = []
    dels: list[changes.Line] = []
    adds: list[changes.Line] = []

    def flush() -> None:
        for k in range(max(len(dels), len(adds))):
            rows.append(_split_row(dels[k] if k < len(dels) else None, adds[k] if k < len(adds) else None, commenting))
        dels.clear()
        adds.clear()

    for line in lines:
        if line.kind == "ctx":
            flush()
            rows.append(_split_row(line, line, commenting))
        elif line.kind == "del":
            if adds:
                flush()
            dels.append(line)
        else:
            adds.append(line)
    flush()
    return rows


def _label(f: changes.FileDiff) -> str:
    if f.status == "renamed" or (f.status == "copied" and f.old_path):
        return f"{esc(f.old_path)} → {esc(f.new_path)}"
    if f.status in ("added", "deleted"):
        return f'{esc(f.path)} <span class="df-st">({f.status})</span>'
    return esc(f.path)


def _hunk_from_top(hunk: changes.Hunk) -> bool:
    first = next((ln for ln in hunk.lines), None)
    return first is not None and (first.old in (None, 1)) and (first.new in (None, 1))


# The side-by-side table's columns: number, sign and text for the old side, then for the new.
SPLIT_COLS = (
    '<colgroup><col class="c-no"><col class="c-sg"><col class="c-tx"><col class="c-no"><col class="c-sg"><col class="c-tx"></colgroup>'
)


def _table_rows(index: int, f: changes.FileDiff, commenting: bool, *, split: bool) -> str:
    """A file's rows, unified or side by side. A fold keeps its unchanged lines hidden in either."""
    span = 6 if split else 4
    prefix = "s" if split else "u"
    draw = (lambda lines: split_rows(lines, commenting)) if split else (lambda lines: [_row(ln, commenting) for ln in lines])
    rows = ["<tbody>"]
    many = len(f.hunks) > 1
    for h_index, hunk in enumerate(f.hunks):
        if many or not _hunk_from_top(hunk):
            rows.append(f'<tr class="hk"><td colspan="{span}">{esc(hunk.header)}</td></tr>')
        run: list[changes.Line] = []
        for k, row in enumerate(changes.rows(hunk)):
            if isinstance(row, changes.Fold):
                rows.extend(draw(run))
                run = []
                fold_id = f"fold-{prefix}{index}-{h_index}-{k}"
                rows.append(
                    f'</tbody><tbody class="fold-at"><tr><td colspan="{span}">'
                    f'<button type="button" class="fold" data-fold="{fold_id}">Show {len(row.lines)} unchanged lines</button>'
                    f'</td></tr></tbody><tbody id="{fold_id}" hidden>'
                    + "".join(draw(row.lines))
                    + "</tbody><tbody>"
                )
            else:
                run.append(row)
        rows.extend(draw(run))
    rows.append("</tbody>")
    return "".join(rows)


def file_html(index: int, f: changes.FileDiff, *, commenting: bool, open_: bool = True, split: bool = False) -> str:
    counts = f'<span class="df-n"><span class="add-n">+{f.added}</span> <span class="del-n">{MINUS}{f.removed}</span></span>'
    attrs = f' data-old-path="{esc(f.old_path or "")}" data-new-path="{esc(f.new_path or "")}"'
    head = f'<summary><code class="df-path">{_label(f)}</code>{counts}</summary>'
    if f.binary:
        body = '<p class="df-note">Binary file, not shown</p>'
    elif not f.hunks:
        body = '<p class="df-note">No line changes</p>'
    else:
        prose = f.path.lower().endswith(PROSE)
        tables = [f'<table class="dt uni{" prose" if prose else ""}">{_table_rows(index, f, commenting, split=False)}</table>']
        if split:
            tables.append(
                f'<table class="dt sbs{" prose" if prose else ""}">{SPLIT_COLS}{_table_rows(index, f, commenting, split=True)}</table>'
            )
        both = " both" if split else ""
        body = f'<div class="df-code{both}">{"".join(tables)}</div>'
    opened = " open" if open_ else ""
    return f'<details class="df" id="f-{index}"{attrs}{opened}>{head}{body}</details>'


def _size(size: changes.CommitSize | None) -> str:
    if size is None:
        return ""
    return (
        f'<span class="add-n">+{size.added}</span> <span class="del-n">{MINUS}{size.removed}</span>'
        f' · {_many(size.files, "file")}'
    )


def commits_body(
    entry: dict, summary: changes.Summary, sizes: dict[str, changes.CommitSize], *,
    ago: Callable[[object], str], keep: dict | None = None,
) -> str:
    """The entry's Commits tab: the change's commits newest first, each with its own size, each a link
    to its diff (against the commit before it) on the Changes tab. A change whose commits are gone
    shows the header with its notice instead."""
    change, entry_id = entry["change"], entry["id"]
    if summary.missing or summary.base_missing:
        return header(entry_id, change, summary, view_link=False)
    if not summary.commits:
        return '<p class="notice">No commits on this branch.</p>'
    items = "".join(
        f'<li><a class="crow" href="{esc(change_url(entry_id, c.sha, keep))}">'
        f'<code>{esc(c.short)}</code><span class="crow-s">{esc(c.subject)}</span>'
        f'<span class="crow-m">{_size(sizes.get(c.sha))}'
        f'{" · " if c.sha in sizes and c.when else ""}{esc(ago(c.when)) if c.when else ""}</span></a></li>'
        for c in summary.commits
    )
    return (
        f'<h2 class="chg-h">{_many(len(summary.commits), "commit")} on <code>{esc(change["branch"])}</code>'
        f' since <code>{esc(target_name(change, summary))}</code></h2><ol class="chg-commits crows">{items}</ol>'
    )


CHEV_L = (
    '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true"><path d="M12.5 4.5 7 10l5.5 5.5"/></svg>'
)
CHEV_R = (
    '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true"><path d="M7.5 4.5 13 10l-5.5 5.5"/></svg>'
)


def commit_nav(entry_id: str, summary: changes.Summary, commit: str, keep: dict | None = None) -> str:
    """Above one commit's diff: back to all the changes, where the commit sits (the first commit is 1),
    and the commit before and after it. An end that has no commit shows its button unavailable."""
    shas = [c.sha for c in summary.commits]  # newest first
    i = shas.index(commit) if commit in shas else 0
    older = shas[i + 1] if i + 1 < len(shas) else None
    newer = shas[i - 1] if i > 0 else None

    def step(sha: str | None, label: str, icon_first: bool) -> str:
        inner = f"{CHEV_L}{label}" if icon_first else f"{label}{CHEV_R}"
        if sha is None:
            return f'<span class="btn cnav-step" aria-disabled="true">{inner}</span>'
        return f'<a class="btn cnav-step" href="{esc(change_url(entry_id, sha, keep))}">{inner}</a>'

    return (
        f'<nav class="cnav" aria-label="Commits">'
        f'<a class="cnav-all" href="{esc(change_url(entry_id, keep=keep))}">{CHEV_L}All changes</a>'
        f'<span class="cnav-pos">Commit {len(shas) - i} of {len(shas)}</span>'
        f'{step(older, "Previous commit", True)}{step(newer, "Next commit", False)}</nav>'
    )


def _files(diff: changes.Diff) -> str:
    items = "".join(
        f'<li><a href="#f-{i}"><code>{_label(f)}</code></a>'
        f'<span class="add-n">+{f.added}</span> <span class="del-n">{MINUS}{f.removed}</span></li>'
        for i, f in enumerate(diff.files, 1)
    )
    return f'<h2 class="chg-h">{_many(len(diff.files), "file")} changed</h2><ul class="chg-files">{items}</ul>'


TWISTY = (
    '<svg class="tw" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true"><path d="M7.5 4.5 13 10l-5.5 5.5"/></svg>'
)
FILES_ICON = (
    '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3.5" width="14" height="13" rx="2"/><path d="M8 3.5v13"/></svg>'
)


def _tree_nodes(diff: changes.Diff) -> dict:
    """The changed files as nested folders, in the diff's own order. A folder is a dict; a file is its index."""
    root: dict = {}
    for i, f in enumerate(diff.files, 1):
        parts = [p for p in f.path.split("/") if p]
        node = root
        for part in parts[:-1]:
            nxt = node.get(part + "/")
            if not isinstance(nxt, dict):
                nxt = node[part + "/"] = {}
            node = nxt
        node[parts[-1] if parts else f.path] = i
    return root


def _squash(name: str, node: dict) -> tuple[str, dict]:
    """A folder that holds only one folder and no files is shown as one row: src/agent_inbox/."""
    while len(node) == 1:
        (only, child), = node.items()
        if not isinstance(child, dict):
            break
        name, node = name + only, child
    return name, node


def _tree_list(node: dict, diff: changes.Diff) -> str:
    items = []
    for name, child in node.items():
        if isinstance(child, dict):
            label, inner = _squash(name, child)
            items.append(
                f'<li class="ft-dir"><details open><summary>{TWISTY}<span class="ft-name">{esc(label.rstrip("/"))}</span></summary>'
                f'{_tree_list(inner, diff)}</details></li>'
            )
        else:
            f = diff.files[child - 1]
            state = f' <span class="df-st">({f.status})</span>' if f.status in ("added", "deleted") else ""
            items.append(
                f'<li class="ft-file"><a href="#f-{child}" data-f="f-{child}" title="{esc(f.path)}">'
                f'<span class="ft-name">{esc(name)}{state}</span>'
                f'<span class="ft-n"><span class="add-n">+{f.added}</span> <span class="del-n">{MINUS}{f.removed}</span></span></a></li>'
            )
    return f'<ul class="ft">{"".join(items)}</ul>'


def file_tree(diff: changes.Diff) -> str:
    """The changed files as a tree, for the column beside the diffs on a wide screen."""
    return (
        f'<nav class="ftree" id="ftree" aria-label="Changed files"><p class="ft-h">{_many(len(diff.files), "file")}</p>'
        f'{_tree_list(_tree_nodes(diff), diff)}</nav>'
    )


def tabs(entry_id: str, current: str, summary: changes.Summary, keep: dict | None = None) -> str:
    """The entry's tabs, Entry, Commits and Changes, like a pull request's Conversation, Commits and
    Files changed. Commits and Changes carry their counts while the change can still be read. All keep
    the list's view."""
    readable = not (summary.missing or summary.base_missing)
    n_commits = f' <span class="etab-n">{len(summary.commits)}</span>' if readable else ""
    n_files = f' <span class="etab-n">{len(summary.files)}</span>' if readable else ""
    on = ' aria-current="page"'
    entry_href = f"/e/{quote(entry_id)}" + (f"?{urlencode(keep)}" if keep else "")
    return (
        f'<nav class="etabs" aria-label="Entry views">'
        f'<a href="{esc(entry_href)}"{on if current == "entry" else ""}>Entry</a>'
        f'<a href="{esc(commits_url(entry_id, keep))}"{on if current == "commits" else ""}>Commits{n_commits}</a>'
        f'<a href="{esc(change_url(entry_id, keep=keep))}"{on if current == "changes" else ""}>Changes{n_files}</a></nav>'
    )


VIEWS = (("unified", "Unified"), ("split", "Split"))


def view_url(entry_id: str, commit: str | None, keep: dict | None = None, **params: str) -> str:
    query = {**(keep or {}), **({"commit": commit} if commit else {})}
    query.update(params)
    return f"/e/{quote(entry_id)}/change?{urlencode(query)}"


def tools(entry_id: str, commit: str | None, view: str, files_open: bool, keep: dict | None = None) -> str:
    """The Unified / Split switch and, on a wide screen, the button that shows or hides the file tree."""
    on = ' aria-current="true"'
    links = "".join(
        f'<a href="{esc(view_url(entry_id, commit, keep, view=value))}"{on if value == view else ""}>{label}</a>'
        for value, label in VIEWS
    )
    toggle = (
        f'<a class="ft-toggle" href="{esc(view_url(entry_id, commit, keep, files="closed" if files_open else "open"))}" '
        f'role="button" aria-controls="ftree" aria-expanded="{"true" if files_open else "false"}">{FILES_ICON}Files</a>'
    )
    return f'<div class="chg-tools">{toggle}<nav class="dview" aria-label="Diff layout">{links}</nav></div>'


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
    view: str = "unified", files_open: bool = True, keep: dict | None = None,
) -> str:
    """The entry's Changes tab, under its title and tabs: the files and their diffs, then the answer;
    on one commit's diff, the row that steps to the commits around it first. A change whose commits are
    gone shows the header with its notice instead. keep is the list's view, which every link here keeps."""
    change, entry_id = entry["change"], entry["id"]
    if summary.missing or summary.base_missing or diff is None:
        return header(entry_id, change, summary, view_link=False) + answer_form
    if not summary.commits:
        return '<p class="notice">No changes on this branch.</p>' + answer_form
    parts = []
    if commit:
        parts.append(commit_nav(entry_id, summary, commit, keep))
        picked = next((c for c in summary.commits if c.sha == commit), None)
        subject = f" · {esc(picked.subject)}" if picked else ""
        heading = f'<h2 class="chg-h chg-view">Commit <code>{esc(commit[:7])}</code>{subject}</h2>'
    else:
        heading = (
            f'<h2 class="chg-h chg-view">All changes on <code>{esc(change["branch"])}</code>'
            f' since <code>{esc(target_name(change, summary))}</code></h2>'
        )
    parts.append(f'<div class="chg-viewbar">{heading}{tools(entry_id, commit, view, files_open, keep)}</div>')
    big = diff.changed_lines > changes.BIG_DIFF_LINES
    split = view == "split"
    diffs = [f'<div class="chg-flist">{_files(diff)}</div>']
    diffs.extend(file_html(i, f, commenting=commenting, open_=not big, split=split) for i, f in enumerate(diff.files, 1))
    if diff.cut:
        diffs.append('<p class="notice warn">This diff is too big to show in full. The files after the last one shown are left out.</p>')
    closed = "" if files_open else " ft-off"
    parts.append(
        f'<div class="chg-body{closed}">{file_tree(diff)}<div class="chg-diffs">{"".join(diffs)}</div></div>'
    )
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
    parts.append(TREE_SCRIPT)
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
# A file can hold two tables, unified and side by side, and CSS shows one: a comment is drawn in
# both, and a selection lives in the table it was made in.
SCRIPT = """<script>
(() => {
const data = JSON.parse(document.getElementById("chg-data").textContent);
let sel = null;
const files = () => [...document.querySelectorAll("details.df")];
const tablesOf = (file) => [...file.querySelectorAll("table.dt")];
const shown = (el) => el.getClientRects().length > 0;
const sbs = (table) => table.classList.contains("sbs");
const pathFor = (file, side) => side === "old" ? file.dataset.oldPath : file.dataset.newPath;
const rowFor = (table, side, n) => table.querySelector(`tr.ln[data-${side}="${n}"]`);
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
// A row for a box or a card: across the unified table; on its own side of the side-by-side one.
function cardRow(table, side, cls, inner) {
  const tr = document.createElement("tr");
  tr.className = cls;
  if (sbs(table)) {
    const card = `<td colspan="3" class="${side === "old" ? "o" : "n"}">${inner}</td>`, gap = '<td colspan="3" class="gap"></td>';
    tr.innerHTML = side === "old" ? card + gap : gap + card;
  } else {
    tr.innerHTML = `<td colspan="4">${inner}</td>`;
  }
  return tr;
}
function mark() {
  document.querySelectorAll("tr.ln.sel").forEach((r) => r.classList.remove("sel", "sel-old", "sel-new"));
  if (!sel) return;
  for (let n = sel.start; n <= sel.end; n++) {
    const r = rowFor(sel.table, sel.side, n);
    if (r) r.classList.add("sel", "sel-" + sel.side);
  }
}
function closeBox() { document.querySelectorAll("tr.cbox").forEach((r) => r.remove()); }
function openBox(text) {
  closeBox();
  mark();
  const end = rowFor(sel.table, sel.side, sel.end);
  if (!end) return;
  unfold(end);
  const at = label({ path: pathFor(sel.file, sel.side), start: sel.start, end: sel.end });
  const tr = cardRow(sel.table, sel.side, "cbox", '<div class="cbox-in"><p class="cbox-at"></p>'
    + '<textarea class="field" rows="3"></textarea><p class="cbox-err notice err" role="alert" hidden></p>'
    + '<div class="pair"><button type="button" class="btn primary" data-save>Save comment</button>'
    + '<button type="button" class="btn" data-cancel>Cancel</button></div></div>');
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
    if (!file) continue;
    for (const table of tablesOf(file)) {
      const row = rowFor(table, c.side, c.end);
      if (!row) continue;
      unfold(row);
      const tr = cardRow(table, c.side, "cmt", '<div class="cmt-in"><p class="cmt-at"></p><p class="cmt-tx"></p>'
        + '<div class="pair"><button type="button" class="btn" data-edit>Edit</button>'
        + '<button type="button" class="btn danger" data-del>Delete</button></div></div>');
      tr.dataset.id = c.id;
      tr.querySelector(".cmt-at").textContent = label(c);
      tr.querySelector(".cmt-tx").textContent = c.text;
      below(row).after(tr);
    }
  }
  ids();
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
// A card's id, the target of its link, goes on the copy in the table that is showing.
function ids() {
  document.querySelectorAll("tr.cmt").forEach((r) => r.removeAttribute("id"));
  document.querySelectorAll("tr.cmt").forEach((r) => {
    if (shown(r.closest("table")) && !document.getElementById("c-" + r.dataset.id)) r.id = "c-" + r.dataset.id;
  });
}
async function send(fields) {
  const res = await fetch(data.post, { method: "POST", body: new URLSearchParams(fields), credentials: "same-origin" });
  const out = await res.json().catch(() => ({ error: "The inbox did not answer." }));
  if (!res.ok || out.error) throw new Error(out.error || "The comment was not saved.");
  data.comments = out.comments;
  render();
}
function pick(btn, extend) {
  const file = btn.closest("details.df"), table = btn.closest("table.dt"), side = btn.dataset.side, n = Number(btn.dataset.line);
  const box = document.querySelector("tr.cbox textarea");
  const blank = !box || !box.value.trim();
  if (sel && !sel.id && sel.table === table && sel.side === side && (extend || (blank && sel.start === sel.end))) {
    sel.start = Math.min(sel.anchor, n);
    sel.end = Math.max(sel.anchor, n);
  } else {
    sel = { file, table, side, start: n, end: n, anchor: n, id: null };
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
    const file = card.closest("details.df");
    sel = { file, table: card.closest("table.dt"), side: c.side, start: c.start, end: c.end, anchor: c.start, id: c.id };
    openBox(c.text);
  } else if (e.target.closest("[data-del]")) {
    send({ action: "delete", id: c.id }).catch((x) => alert(x.message));
  }
});
render();
// Crossing the width where the side-by-side table shows moves the card ids to the table now showing.
matchMedia("(min-width: 900px)").addEventListener("change", ids);
if (location.hash.startsWith("#c-")) {
  const to = document.getElementById(location.hash.slice(1));
  if (to) to.scrollIntoView({ block: "center" });
}
})();
</script>"""

# The file tree beside the diffs: its button shows or hides it and remembers that in a cookie, and
# the file whose diff is at the top of the screen is marked in it.
TREE_SCRIPT = """<script>
(() => {
const layout = document.querySelector(".chg-body"), tree = document.getElementById("ftree");
const toggle = document.querySelector(".ft-toggle");
if (!layout || !tree) return;
if (toggle) toggle.addEventListener("click", (e) => {
  e.preventDefault();
  const off = layout.classList.toggle("ft-off");
  toggle.setAttribute("aria-expanded", off ? "false" : "true");
  document.cookie = `ib_diff_files=${off ? "closed" : "open"}; Path=/; Max-Age=31536000; SameSite=Lax`;
  spy();
});
const links = new Map([...tree.querySelectorAll("a[data-f]")].map((a) => [a.dataset.f, a]));
let current = null, queued = false;
function spy() {
  queued = false;
  if (!tree.getClientRects().length) return;
  const top = (parseFloat(getComputedStyle(document.body).getPropertyValue("--bar-h")) || 57) + 24;
  let at = null;
  for (const f of document.querySelectorAll("details.df")) {
    if (f.getBoundingClientRect().top <= top) at = f; else break;
  }
  const a = links.get((at || document.querySelector("details.df") || {}).id);
  if (a === current) return;
  if (current) { current.classList.remove("on"); current.removeAttribute("aria-current"); }
  current = a || null;
  if (!current) return;
  current.classList.add("on");
  current.setAttribute("aria-current", "location");
  const box = tree.getBoundingClientRect(), r = current.getBoundingClientRect();
  if (r.top < box.top || r.bottom > box.bottom) tree.scrollTop += r.top - box.top - box.height / 3;
}
addEventListener("scroll", () => { if (!queued) { queued = true; requestAnimationFrame(spy); } }, { passive: true });
addEventListener("resize", spy);
spy();
})();
</script>"""
