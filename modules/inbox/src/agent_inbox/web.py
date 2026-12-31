from __future__ import annotations

import html
import json
import os
import re
from collections import Counter
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse
from zoneinfo import ZoneInfo

from markdown_it import MarkdownIt
from psycopg.types.json import Jsonb

from agent_inbox import artifacts, change_view, changes, db, grouping, improve, reach, store, topic_graph, topics, webapp
from agent_inbox.constants import FRAME_PORT, HTTP_PORT, NOTIFY_CHANNEL
from agent_inbox.errors import ConflictError, NotFoundError, StoreError, ValidationError
from agent_inbox.frame import QueuedServer, bridged

HISTORY_STATES = ("answered", "delivered", "read", "expired", "withdrawn", "superseded", "undelivered", "archived")
# Answered questions and read reports are done from the visitor's side; the
# default view leaves them to History.
DONE_STATES = {"answered", "delivered", "read"}
HIDDEN_STATES = {"archived", "withdrawn", "superseded"}
ACTIVE_STATES = ("open", "unread", "undelivered", "expired")
FEED_PAGE_SIZE = 100
# Seconds between two signs of life on /events. Writing one is how the server finds out that a page was closed.
STREAM_BEAT = 10
FRAME_ORIGIN = f"http://127.0.0.1:{FRAME_PORT}"
# The ana panel serves every item at <panel>/#/issues/<project>/<id>. The tailnet name, so the link opens on the phone too.
ANA_PANEL_URL = "https://ana.home"
GROUP_LABELS = (
    ("none", "None"), ("project", "Project"), ("topic", "Topic"), ("intent", "Intent"), ("tree", "Topic tree"),
)
GROUP_COOKIE = "ib_group"
GROUP_MAX_AGE = 365 * 24 * 3600
FINISHED_COOKIE = "ib_finished"
SEEN_COOKIE = "ib_seen"
# needs is the feed's own order: open questions, then unread reports, then the rest. The others name store.ORDERS.
SORT_LABELS = (
    ("needs", "Needs you first"), ("newest", "Newest"), ("oldest", "Oldest"),
    ("urgent", "Urgent first"), ("updated", "Last activity"),
)
SORTS = tuple(value for value, _ in SORT_LABELS)
SORT_COOKIE = "ib_sort"
# The diff page's layout and whether its file tree is open: view preferences, kept like Group by.
DIFF_VIEWS = ("unified", "split")
DIFF_VIEW_COOKIE = "ib_diff_view"
DIFF_FILES_COOKIE = "ib_diff_files"
# An entry with a change has two more tabs than Entry: their paths under /e/<id>, and their page titles.
TAB_PATHS = {"commits": "/commits", "changes": "/change"}
TAB_TITLES = {"commits": "Commits", "changes": "Changes"}
# The filters and view controls a link carries from the feed to an entry and back.
VIEW_KEYS = ("activity", "kind", "state", "history", "project", "engine", "intent", "group", "sort")
# The bar's project picker scopes every view. A cookie, like Group by, so it holds across tabs, pages and reloads.
PROJECT_COOKIE = "ib_project"
ALL_PROJECTS = "all"
# The filters a link carries from the feed to an entry and back. The project is not one: the picker's cookie holds it.
LINK_KEYS = tuple(key for key in VIEW_KEYS if key != "project")

_ICON_DIR = Path(__file__).with_name("icons")
_ICONS = {
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
    "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
}

_HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{title}</title>
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<style>
:root {{
  --bg: #ffffff; --ink: #111827; --mute: #6b7280; --surf: #f3f4f6; --line: #e5e7eb; --field: #d1d5db;
  --accent: #2563eb; --accent-press: #1d4ed8; --link: #2563eb;
  --blue-t: #dbeafe; --blue-i: #1d4ed8; --green-t: #dcfce7; --green-i: #166534; --green-d: #16a34a;
  --amber-t: #fef3c7; --amber-i: #92400e; --amber-d: #d97706; --red-t: #fee2e2; --red-i: #991b1b; --red-d: #dc2626;
  --grey-t: #f3f4f6; --grey-i: #4b5563; --me: #dbeafe; --code: #ffffff; --pop: #ffffff;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: #111418; --ink: #e5e7eb; --mute: #9ca3af; --surf: #1c2027; --line: #2a2f37; --field: #3d434d;
    --link: #60a5fa;
    --blue-t: #1e3a5f; --blue-i: #bfdbfe; --green-t: #14351f; --green-i: #86efac; --green-d: #22c55e;
    --amber-t: #3a2a0a; --amber-i: #fcd34d; --amber-d: #f59e0b; --red-t: #3b1414; --red-i: #fca5a5; --red-d: #ef4444;
    --grey-t: #23272e; --grey-i: #c3c8cf; --me: #1e3a5f; --code: #111418; --pop: #1c2027;
  }}
}}
* {{ box-sizing: border-box; }}
html {{ -webkit-text-size-adjust: 100%; scrollbar-color: var(--field) transparent; }}
body {{ margin: 0; background: var(--bg); color: var(--ink); font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  -webkit-font-smoothing: antialiased; overflow-wrap: anywhere; }}
::selection {{ background: var(--blue-t); color: var(--ink); }}
a {{ color: var(--link); text-underline-offset: 2px; }}
:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
input, textarea, select, button {{ font: inherit; color: inherit; caret-color: var(--accent); }}
.bar {{ position: sticky; top: 0; z-index: 2; background: var(--bg); border-bottom: 1px solid var(--line); }}
/* The top bar: back or title and the tools on the first row, the view pills on the second. Wide split pages fit both on one row.
   --bar-h is its height, for everything that sticks below it. */
:root {{ --bar-h: 109px; --col: 1040px; }}
.bar-in {{ max-width: var(--col); margin: 0 auto; display: grid; grid-template-columns: minmax(0, 1fr) auto; grid-template-rows: 56px auto;
  grid-template-areas: "lead tools" "tabs tabs"; align-items: center; column-gap: 12px;
  padding: 0 max(16px, env(safe-area-inset-right)) 0 max(16px, env(safe-area-inset-left)); }}
.bar-in > .lead {{ grid-area: lead; display: flex; align-items: center; gap: 12px; min-width: 0; }}
/* The project picker beside the title: a pill like the tools, blue while it names one project.
   Its select is 44px tall for the tap, with a transparent border so the pill reads 36px.
   The tools keep their width; the title side takes the rest, and a long name ellipsizes in it. */
.bar-in > .lead > :not(.proj) {{ flex: none; white-space: nowrap; }}
.proj {{ display: flex; align-items: center; gap: 8px; flex: 0 1 auto; min-width: 0; }}
.proj .sel {{ position: relative; display: flex; min-width: 0; }}
.proj select {{ min-width: 0; max-width: 220px; height: 44px; min-height: 44px; padding: 0 30px 0 14px;
  border: 0 solid transparent; border-width: 4px 0; border-radius: 22px; background: var(--surf); background-clip: padding-box;
  -webkit-appearance: none; appearance: none; color: var(--ink); font-size: 16px; font-weight: 600;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: pointer; field-sizing: content; }}
.proj select:hover {{ background-color: var(--line); }}
.proj.on select {{ background-color: var(--blue-t); color: var(--blue-i); }}
.proj .sel::after {{ content: ""; position: absolute; top: 50%; right: 13px; width: 6px; height: 6px; margin-top: -5px;
  border: solid currentColor; border-width: 0 2px 2px 0; transform: rotate(45deg); color: var(--mute); pointer-events: none; }}
.proj.on .sel::after {{ color: var(--blue-i); }}
.proj .go {{ min-height: 36px; padding: 0 12px; }}
.js .proj .go {{ display: none; }}
.bar-in > .tools {{ grid-area: tools; justify-self: end; }}
.bar h1 {{ margin: 0; font-size: 20px; line-height: 1.2; font-weight: 650; }}
.back {{ display: inline-flex; align-items: center; gap: 4px; min-height: 44px; margin-left: -10px; padding: 0 10px;
  border-radius: 10px; font-weight: 550; text-decoration: none; }}
.back svg {{ width: 20px; height: 20px; }}
.back:hover {{ background: var(--surf); }}
.since {{ display: inline-flex; align-items: center; gap: 6px; color: var(--blue-i); font-size: 14px; font-weight: 550;
  white-space: nowrap; font-variant-numeric: tabular-nums; }}
.since::before {{ content: ""; flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--accent); }}
main {{ max-width: var(--col); margin: 0 auto; padding: 20px max(16px, env(safe-area-inset-right)) 48px max(16px, env(safe-area-inset-left)); }}
.pane-toggle {{ display: none; align-items: center; gap: 6px; height: 36px; padding: 0 12px; border: 0; border-radius: 18px;
  background: var(--surf); color: var(--ink); font-size: 15px; font-weight: 600; cursor: pointer; }}
.split .pane-toggle {{ display: inline-flex; }}
.pane-toggle svg {{ width: 18px; height: 18px; }}
.pane-toggle:hover {{ background: var(--line); }}
.pane-toggle[aria-expanded="true"] {{ background: var(--blue-t); color: var(--blue-i); }}
.pane-scrim {{ display: none; }}
.notice {{ margin: 0 0 16px; padding: 12px 14px; border-radius: 12px; background: var(--blue-t); color: var(--blue-i); }}
.notice.err {{ background: var(--red-t); color: var(--red-i); }}
.notice.warn {{ background: var(--amber-t); color: var(--amber-i); }}
.notice a {{ color: inherit; font-weight: 600; }}
.notice.blocker p {{ margin: 0; }}
.notice.blocker .blocked {{ padding: 4px 0 0; color: inherit; }}
.notice.blocker .blocked a {{ color: inherit; text-decoration: underline; }}
.notice code {{ font: 14px ui-monospace, SFMono-Regular, Menlo, monospace; padding: 1px 5px; border-radius: 4px; background: rgb(0 0 0 / .08); }}
@media (prefers-color-scheme: dark) {{ .notice code {{ background: rgb(255 255 255 / .1); }} }}
.chip {{ display: inline-flex; align-items: center; gap: 6px; min-height: 26px; padding: 0 10px; border-radius: 13px;
  font-size: 13px; font-weight: 600; line-height: 1; white-space: nowrap; background: var(--grey-t); color: var(--grey-i); }}
.chip i {{ width: 7px; height: 7px; border-radius: 50%; background: currentColor; }}
.chip.green {{ background: var(--green-t); color: var(--green-i); }} .chip.green i {{ background: var(--green-d); }}
.chip.blue {{ background: var(--blue-t); color: var(--blue-i); }}
.chip.amber {{ background: var(--amber-t); color: var(--amber-i); }} .chip.amber i {{ background: var(--amber-d); }}
.chip.red {{ background: var(--red-t); color: var(--red-i); }} .chip.red i {{ background: var(--red-d); }}
.chip .ticks {{ width: 15px; height: 14px; margin-left: -2px; }}
.av {{ flex: none; display: grid; place-items: center; width: 40px; height: 40px; border-radius: 50%; font-size: 16px; font-weight: 650; }}
.av {{ position: relative; }}
.av.emoji {{ font-size: 22px; font-weight: 400; line-height: 1; background: var(--surf); }}
.av.sm.emoji {{ font-size: 16px; }}
.av img {{ width: 100%; height: 100%; object-fit: cover; display: block; border-radius: 50%; }}
.kb {{ position: absolute; right: -3px; bottom: -3px; display: grid; place-items: center; width: 18px; height: 18px; border-radius: 50%;
  box-shadow: 0 0 0 2px var(--bg); }}
.kb svg {{ width: 12px; height: 12px; }}
.kb.q {{ background: var(--accent); color: #fff; }}
.kb.r {{ background: var(--grey-i); color: var(--bg); }}
.item:hover .kb {{ box-shadow: 0 0 0 2px var(--surf); }}
.av.sm {{ width: 28px; height: 28px; font-size: 13px; }}
.av0 {{ background: #fde2e1; color: #9f1c1c; }} .av1 {{ background: #feebc8; color: #8a4b08; }} .av2 {{ background: #dcfce7; color: #166534; }}
.av3 {{ background: #dbeafe; color: #1d4ed8; }} .av4 {{ background: #e0f2fe; color: #075985; }} .av5 {{ background: #ccfbf1; color: #115e59; }}
.av6 {{ background: #fce7f3; color: #9d174d; }}
@media (prefers-color-scheme: dark) {{
  .av0 {{ background: #4a1d1f; color: #fecaca; }} .av1 {{ background: #45290d; color: #fed7aa; }} .av2 {{ background: #14351f; color: #bbf7d0; }}
  .av3 {{ background: #1e3a5f; color: #bfdbfe; }} .av4 {{ background: #0c3448; color: #bae6fd; }} .av5 {{ background: #0f3a36; color: #99f6e4; }}
  .av6 {{ background: #46162f; color: #fbcfe8; }}
}}
.id {{ font: 13px ui-monospace, SFMono-Regular, Menlo, monospace; }}
.tabs {{ display: flex; justify-content: safe center; gap: 8px; overflow-x: auto; margin: 0 -16px 12px; padding: 0 16px; scrollbar-width: none; }}
.tabs a {{ flex: none; display: inline-flex; align-items: center; gap: 7px; min-height: 36px; padding: 0 14px; border-radius: 18px;
  background: var(--surf); color: var(--ink); font-size: 15px; font-weight: 550; text-decoration: none; white-space: nowrap; }}
.tabs a:hover {{ background: var(--line); }}
.tabs a[aria-current="page"] {{ background: var(--accent); color: #fff; }}
.tabs .n {{ font-size: 13px; font-weight: 600; color: var(--mute); font-variant-numeric: tabular-nums; }}
.tabs a[aria-current="page"] .n {{ color: var(--accent); background: #fff; border-radius: 10px; padding: 0 6px; line-height: 20px; }}
.tabs a {{ position: relative; }}
.tabs a::after {{ content: ""; position: absolute; inset: -4px 0; }}
.tabs {{ padding-block: 4px; margin-top: -4px; mask-image: linear-gradient(to left, transparent, #000 16px);
  -webkit-mask-image: linear-gradient(to left, transparent, #000 16px); }}
@media (max-width: 479px) {{ .tabs {{ gap: 4px; }} .tabs a {{ gap: 5px; padding: 0 8px; }} .bar .since .lg {{ display: none; }} }}
@media (max-width: 379px) {{ .tabs a {{ padding: 0 6px; }} }}
.bar .tabs {{ grid-area: tabs; margin: 0 -16px; padding: 4px 16px 12px; }}
.tools {{ display: flex; align-items: center; gap: 12px; }}
.step {{ position: relative; display: inline-flex; align-items: center; gap: 2px; height: 36px; padding: 0 10px 0 14px; border-radius: 18px;
  background: var(--surf); color: var(--ink); font-size: 15px; font-weight: 600; text-decoration: none; }}
.step::after {{ content: ""; position: absolute; inset: -4px 0; }}
.step svg {{ width: 18px; height: 18px; }}
a.step:hover {{ background: var(--line); }}
a.step:active {{ transform: translateY(1px); }}
.filt {{ position: relative; flex: none; }}
.filt summary {{ position: relative; display: grid; place-items: center; width: 44px; height: 36px; border-radius: 18px;
  background: var(--surf); list-style: none; cursor: pointer; }}
.filt summary::-webkit-details-marker {{ display: none; }}
.filt summary::after {{ content: ""; position: absolute; inset: -4px 0; }}
.filt summary:hover, .filt[open] summary {{ background: var(--line); }}
.filt.on summary {{ background: var(--blue-t); color: var(--blue-i); }}
.filt summary svg {{ width: 18px; height: 18px; }}
.filt summary b {{ position: absolute; top: -5px; right: -5px; display: grid; place-items: center; min-width: 20px; height: 20px; padding: 0 5px;
  border: 2px solid var(--bg); border-radius: 10px; background: var(--accent); color: #fff; font-size: 11px; font-weight: 700; line-height: 1; }}
.filt form {{ position: absolute; top: calc(100% + 8px); right: 0; z-index: 3; display: grid; gap: 14px; width: min(300px, calc(100vw - 32px));
  padding: 16px; border-radius: 14px; background: var(--pop); box-shadow: 0 10px 30px rgb(0 0 0 / .16), 0 2px 6px rgb(0 0 0 / .08); }}
.filt label {{ display: grid; gap: 6px; color: var(--mute); font-size: 13px; font-weight: 600; }}
.filt select {{ width: 100%; color: var(--ink); font-size: 16px; font-weight: 400; }}
.filt .pair .btn {{ min-height: 44px; color: var(--ink); }}
.js .filt .go {{ display: none; }}
.js .filt .pair:not(:has(a)) {{ display: none; }}
.toolbar {{ display: flex; align-items: center; justify-content: space-between; gap: 8px;
  margin: -20px -16px 4px; padding: 6px 16px; border-bottom: 1px solid var(--line); background: var(--bg); }}
.tb-form {{ display: flex; align-items: center; gap: 8px; flex: 1 1 auto; min-width: 0; }}
.tb-ctl {{ position: relative; display: inline-flex; align-items: center; min-width: 0; flex: 0 1 auto;
  height: 44px; padding: 0 26px 0 12px; border: 0 solid transparent; border-width: 4px 0; border-radius: 22px;
  background: var(--surf); background-clip: padding-box; cursor: pointer; }}
.tb-ctl:hover {{ background-color: var(--line); }}
.tb-lbl {{ flex: none; margin-right: 6px; color: var(--mute); font-size: 13px; font-weight: 600; }}
.tb-ctl select {{ min-width: 0; max-width: 100%; height: 36px; min-height: 36px; padding: 0; border: 0; border-radius: 0;
  background: transparent; -webkit-appearance: none; appearance: none; color: var(--ink);
  font-size: 16px; font-weight: 550; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  cursor: pointer; field-sizing: content; }}
.tb-ctl select:focus-visible {{ outline: none; }}
.tb-ctl:has(select:focus-visible) {{ outline: 2px solid var(--accent); outline-offset: -2px; }}
.tb-ctl::after {{ content: ""; position: absolute; top: 50%; right: 13px; width: 6px; height: 6px; margin-top: -5px;
  border: solid currentColor; border-width: 0 2px 2px 0; transform: rotate(45deg); color: var(--mute); pointer-events: none; }}
.toolbar .go {{ min-height: 36px; padding: 0 12px; }}
.js .toolbar .go {{ display: none; }}
.toolbar .filt summary {{ width: auto; min-width: 44px; padding: 0 14px; display: inline-flex; align-items: center; gap: 6px;
  font-size: 14px; font-weight: 600; }}
@media (max-width: 479px) {{
  .toolbar, .tb-form {{ gap: 6px; }}
  .tb-ctl {{ padding: 0 22px 0 10px; }}
  .tb-ctl::after {{ right: 9px; }}
  .tb-lbl {{ margin-right: 4px; font-size: 12px; }}
  .toolbar .filt summary {{ width: 44px; padding: 0; justify-content: center; }}
  .toolbar .filt summary .lg {{ display: none; }}
}}
@media (min-width: 760px) {{
  .toolbar {{ margin: -20px 0 6px; padding: 10px 0; border-bottom: 0; }}
}}
select {{ min-height: 44px; padding: 0 12px; border: 1px solid var(--field); border-radius: 10px; background: var(--bg); }}
.btn {{ display: inline-flex; align-items: center; justify-content: center; min-height: 44px; padding: 0 16px; border-radius: 10px;
  border: 1px solid var(--field); background: var(--bg); font-weight: 600; cursor: pointer; text-decoration: none; }}
.btn:hover {{ background: var(--surf); }}
.btn:active {{ transform: translateY(1px); }}
.btn.primary {{ width: 100%; min-height: 50px; border: 0; background: var(--accent); color: #fff; }}
.btn.primary:hover {{ background: var(--accent-press); }}
.btn.danger {{ color: var(--red-i); }}
form.dismiss {{ margin: 0 0 20px; }}
form.dismiss .btn {{ width: 100%; min-height: 50px; }}
.dismiss-actions {{ display: flex; align-items: start; gap: 8px; }}
.dismiss-actions .dismiss {{ flex: 1; }}
.dismiss-actions .improve-split .btn {{ min-height: 50px; }}
.dismiss-actions .improve-menu {{ left: 0; right: auto; }}
.btn:disabled, fieldset:disabled .btn {{ opacity: .45; cursor: not-allowed; transform: none; }}
.btn.busy {{ pointer-events: none; }}
.btn.busy::after {{ content: ""; width: 16px; height: 16px; margin-left: 8px; flex: none; border: 2px solid currentColor;
  border-right-color: transparent; border-radius: 50%; animation: spin .7s linear infinite; }}
@keyframes spin {{ to {{ transform: rotate(360deg); }} }}
.list {{ list-style: none; margin: 0 -16px; padding: 0; }}
.item {{ display: flex; align-items: center; min-height: 72px; border-bottom: 1px solid var(--line); }}
.row-body {{ flex: 1; min-width: 0; }}
.row-body.has-foot .row {{ min-height: 0; padding-bottom: 6px; }}
.row-foot {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; padding: 2px 16px 10px 56px; }}
.row-foot > .copy-id:first-child {{ margin-left: -6px; }}
.copy-id {{ position: relative; display: inline-flex; align-items: center; gap: 5px;
  min-height: 26px; padding: 2px 6px; border: 0; border-radius: 6px;
  background: transparent; color: var(--mute); font: inherit; line-height: 1.2; cursor: pointer; }}
.copy-id::after {{ content: ""; position: absolute; inset: -9px 0; }}
.copy-id:hover {{ background: rgb(127 127 127 / .14); color: var(--ink); }}
.copy-id:active {{ transform: translateY(1px); }}
.copy-id .id {{ font: 13px/1.2 ui-monospace, SFMono-Regular, Menlo, monospace; }}
.copy-id svg {{ width: 13px; height: 13px; flex: none; }}
.copy-id .copy-ic {{ display: inline-flex; align-items: center; opacity: .75; }}
.copy-id:hover .copy-ic {{ opacity: 1; }}
.copy-id .copy-ok {{ display: none; align-items: center; gap: 3px;
  font: 600 12px/1.2 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; color: var(--green-i); }}
.copy-id.copied .copy-ic {{ display: none; }}
.copy-id.copied .copy-ok {{ display: inline-flex; }}
.sr-only {{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }}
.blocked {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0 12px; margin: 0; padding: 0 16px 10px 56px;
  color: var(--mute); font-size: 13px; }}
.blocked a {{ display: inline-flex; align-items: center; min-height: 32px; color: var(--accent); font-weight: 600;
  font-variant-numeric: tabular-nums; text-decoration: none; }}
.blocked a:hover {{ text-decoration: underline; }}
.blocked:has(+ .row-foot) {{ padding-bottom: 2px; }}
.pane .blocked {{ padding-left: 68px; }}
.pane .row-foot {{ padding-left: 68px; }}
.pane .row-body:has(.row[aria-current="page"]) {{ background: var(--line); }}
.pane .row-body:has(.row[aria-current="page"]) .kb {{ box-shadow: 0 0 0 2px var(--line); }}
.entry-origin {{ margin: 0 0 12px; }}
.origin-pill {{ display: inline-flex; align-items: center; flex-wrap: wrap; gap: 3px 6px;
  max-width: 100%; padding: 3px 8px; border: 1px solid var(--line); border-radius: 999px;
  color: var(--ink); background: var(--surf); font-size: 12px; line-height: 1.4;
  text-decoration: none; overflow-wrap: anywhere; }}
a.origin-pill:hover {{ border-color: var(--accent); }}
.origin-pill svg {{ width: 14px; height: 14px; flex: none; }}
.origin-state {{ display: inline-flex; align-items: center; gap: 4px; color: var(--grey-i); white-space: nowrap; }}
.origin-state::before {{ content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }}
.origin-state[data-state="live"]::before {{ background: var(--green-d); }}
.origin-state[data-state="unknown"]::before {{ background: none; border: 1px solid currentColor; }}
.origin-detail, .origin-intent {{ margin: 4px 0 0; color: var(--mute); font-size: 13px; overflow-wrap: anywhere; }}
.entry-origin + .crumbs ol {{ margin-top: -4px; }}
.pick {{ flex: none; display: grid; place-items: center; width: 44px; min-height: 72px; padding-left: 8px; cursor: pointer; }}
.pick input {{ width: 18px; height: 18px; margin: 0; accent-color: var(--accent); }}
.row {{ flex: 1; min-width: 0; display: grid; grid-template-columns: 40px minmax(0, 1fr) auto; grid-template-areas: "av title time" "av meta meta" "av chips chips";
  column-gap: 12px; row-gap: 2px; align-items: center; min-height: 72px; padding: 12px 16px 12px 4px; color: inherit; text-decoration: none; }}
.item:hover {{ background: var(--surf); }}
.row .av {{ grid-area: av; align-self: center; }}
.row b {{ grid-area: title; font-weight: 600; line-height: 1.35; overflow: hidden;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }}
.row.unread b::before {{ content: ""; display: inline-block; width: 8px; height: 8px; margin: 0 8px 2px 0; border-radius: 50%; background: var(--accent); }}
.row small {{ grid-area: meta; color: var(--mute); font-size: 14px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.row .sg {{ grid-area: sg; min-width: 0; color: var(--mute); font-size: 14px; line-height: 1.35;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.row .sg span {{ color: var(--grey-i); }}
.row time {{ grid-area: time; justify-self: end; color: var(--mute); font-size: 13px; font-variant-numeric: tabular-nums; }}
.row .ctx {{ grid-area: ctx; display: flex; min-width: 0; color: var(--mute); font-size: 12px; line-height: 1.3; white-space: nowrap; }}
.row .ctx-id {{ flex: none; max-width: 100%; overflow: hidden; text-overflow: ellipsis; }}
.row .ctx-title {{ min-width: 0; overflow: hidden; text-overflow: ellipsis; }}
.row .ctx-more {{ flex: none; }}
.row .ctx-lead {{ flex: 0 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; }}
.row .ctx-last {{ flex: none; max-width: 100%; overflow: hidden; text-overflow: ellipsis; }}
/* A long last name still leaves the names before it room for an ellipsis. */
.row .ctx-lead + .ctx-last {{ max-width: calc(100% - 1.5em); }}
.row .ctx-more + .ctx-lead + .ctx-last {{ max-width: calc(100% - 3.5em); }}
.row.has-ctx {{ grid-template-areas: "av ctx ctx" "av title time" "av meta meta" "av chips chips"; }}
.row.has-sg {{ grid-template-areas: "av title time" "av sg sg" "av meta meta" "av chips chips"; }}
.row.has-ctx.has-sg {{ grid-template-areas: "av ctx ctx" "av title time" "av sg sg" "av meta meta" "av chips chips"; }}
.day h2 {{ position: sticky; top: calc(var(--bar-h) - 1px); z-index: 1; margin: 0 -16px; padding: 16px 16px 8px; background: var(--bg);
  color: var(--mute); font-size: 13px; font-weight: 650; line-height: 1.2; }}
.day:first-child h2 {{ padding-top: 4px; }}
.activity-group {{ border-bottom: 1px solid var(--line); }}
.activity-group summary {{ cursor: pointer; padding: 14px 0; }}
.activity-group summary span {{ color: var(--mute); }}
.activity-group ul {{ margin: 0 0 12px; padding-inline-start: 24px; }}
.activity-group li {{ padding-block: 6px; overflow-wrap: anywhere; }}
.row .chips {{ grid-area: chips; display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }}
.grp h2 {{ position: sticky; top: calc(var(--bar-h) - 1px); z-index: 1; margin: 0 -16px; padding: 16px 16px 8px; background: var(--bg);
  color: var(--mute); font-size: 13px; font-weight: 650; line-height: 1.2; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.grp:first-child h2 {{ padding-top: 4px; }}
.grp h3 {{ margin: 0 -16px; padding: 12px 16px 6px 32px; color: var(--mute); font-size: 13px; font-weight: 600; line-height: 1.2;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.empty {{ padding: 48px 0; text-align: center; color: var(--mute); }}
.empty b {{ display: block; color: var(--ink); font-size: 17px; margin-bottom: 4px; }}
.actions {{ position: sticky; bottom: 0; display: none; gap: 8px; margin: 0 -16px; padding: 12px 16px calc(12px + env(safe-area-inset-bottom));
  background: var(--bg); border-top: 1px solid var(--line); }}
.actions .btn {{ flex: 1; }}
form:has(.pick input:checked) .actions {{ display: flex; }}
.title {{ margin: 0 0 12px; font-size: 22px; line-height: 1.3; font-weight: 650; letter-spacing: -0.01em; text-wrap: balance; }}
.meta {{ display: flex; align-items: center; flex-wrap: wrap; gap: 6px 10px; margin: 0 0 8px; color: var(--mute); font-size: 15px; }}
.meta.who {{ flex-wrap: nowrap; align-items: flex-start; }}
.meta.who > span:last-child {{ flex: 1; min-width: 0; padding-top: 3px; }}
.meta .nw, .origin-detail .nw {{ white-space: nowrap; }}
.meta.sub {{ margin-bottom: 16px; }}
.sub-actions {{ margin-left: auto; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
.improve-split {{ position: relative; display: inline-flex; align-items: stretch; }}
.improve-split .improve-form {{ margin: 0; display: flex; }}
.improve-split .btn {{ position: relative; min-height: 36px; font-size: 15px; color: var(--ink); }}
.improve-split .btn::after {{ content: ""; position: absolute; inset: -4px 0; }}
.improve-split .btn:focus-visible {{ z-index: 1; }}
.improve-split .improve-main {{ padding: 0 11px 0 14px; border-radius: 18px 0 0 18px; border-right: 0; }}
.improve-split .improve-toggle {{ min-width: 34px; padding: 0 9px 0 7px; border-radius: 0 18px 18px 0; }}
.improve-split .improve-toggle svg {{ width: 16px; height: 16px; }}
.improve-menu {{ position: absolute; top: calc(100% + 8px); right: 0; z-index: 3; min-width: 224px; padding: 6px;
  border-radius: 14px; background: var(--pop); box-shadow: 0 10px 30px rgb(0 0 0 / .16), 0 2px 6px rgb(0 0 0 / .08); }}
.improve-choice {{ display: flex; align-items: center; width: 100%; min-height: 44px; padding: 0 12px; border: 0;
  border-radius: 10px; background: transparent; color: var(--ink); font-size: 15px; font-weight: 550; text-align: left; cursor: pointer; }}
.improve-choice:hover {{ background: var(--surf); }}
.improve-choice:disabled {{ background: transparent; color: var(--mute); cursor: not-allowed; }}
.improve-status {{ display: flex; align-items: center; gap: 10px; }}
.improve-status .spin {{ width: 16px; height: 16px; flex: none; border: 2px solid currentColor; border-right-color: transparent;
  border-radius: 50%; animation: spin .7s linear infinite; }}
/* The entry's "…" menu in the bar: a pill like Filters that opens a popover holding Dismiss, and Leave feedback
   on a page with no Improve menu. */
.more-menu {{ position: relative; flex: none; }}
.more-menu summary {{ position: relative; display: grid; place-items: center; width: 44px; height: 36px; border-radius: 18px;
  background: var(--surf); list-style: none; cursor: pointer; }}
.more-menu summary::-webkit-details-marker {{ display: none; }}
.more-menu summary::after {{ content: ""; position: absolute; inset: -4px 0; }}
.more-menu summary:hover, .more-menu[open] summary {{ background: var(--line); }}
.more-menu summary svg {{ width: 18px; height: 18px; }}
.more-menu .menu {{ position: absolute; top: calc(100% + 8px); right: 0; z-index: 3; display: grid; min-width: 200px; padding: 6px;
  border-radius: 14px; background: var(--pop); box-shadow: 0 10px 30px rgb(0 0 0 / .16), 0 2px 6px rgb(0 0 0 / .08); }}
.more-menu form {{ margin: 0; }}
.more-menu .menu .btn {{ width: 100%; justify-content: flex-start; min-height: 44px; padding: 0 12px; border: 0; background: transparent;
  color: var(--ink); font-size: 15px; }}
.more-menu .menu .btn:hover {{ background: var(--surf); }}
.sum {{ position: relative; margin: 0 0 20px; padding: 14px 16px; border-radius: 12px; background: var(--surf); }}
.sum > :first-child {{ margin-top: 0; }} .sum > :nth-last-child(2) {{ margin-bottom: 0; }}
/* The thumbs sit at the end of the summary's last line, which leaves room for them; under it when it is not a paragraph. */
.sum > p:nth-last-child(2)::after {{ content: ""; display: inline-block; width: 80px; }}
.sum > :not(p):nth-last-child(2) {{ margin-bottom: 32px; }}
.rate {{ position: absolute; right: 3px; bottom: 4px; display: flex; }}
.rate button {{ display: grid; place-items: center; width: 44px; height: 44px; padding: 0; border: 0; border-radius: 22px;
  background: transparent; color: var(--mute); cursor: pointer; }}
.rate button:hover {{ color: var(--ink); }}
.rate button[aria-pressed="true"] {{ color: var(--accent); }}
.rate button[aria-pressed="true"] svg {{ fill: currentColor; }}
.rate svg {{ width: 19px; height: 19px; }}
.rate-fail {{ margin: -12px 0 20px; color: var(--red-i); font-size: 14px; }}
.md :is(img, video, table, pre) {{ max-width: 100%; }}
.md :is(h1, h2, h3, h4) {{ margin: 20px 0 6px; font-size: 17px; line-height: 1.35; font-weight: 650; }}
.md code {{ font: 14px ui-monospace, SFMono-Regular, Menlo, monospace; padding: 1px 5px; border-radius: 4px; background: var(--surf); }}
.sum code {{ background: var(--code); }}
.md pre {{ white-space: pre-wrap; padding: 12px; border-radius: 10px; background: var(--surf); }}
.md pre code {{ padding: 0; background: none; }}
.md table {{ border-collapse: collapse; display: block; overflow-x: auto; }}
.md th, .md td {{ border: 1px solid var(--line); padding: 6px 10px; text-align: left; }}
.entry-fold {{ margin: 0 0 20px; }}
/* links under the title (the source first) and the digest: never folded (0181). */
.links {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 16px; }}
.links a {{ flex: 1 1 15rem; max-width: 100%; min-width: 0; min-height: 44px; display: flex; flex-direction: column;
  justify-content: center; gap: 2px; padding: 9px 14px; border: 1px solid var(--line); border-radius: 10px;
  background: var(--bg); color: var(--ink); text-decoration: none; }}
.links a:hover {{ background: var(--surf); border-color: var(--field); }}
.links a:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
.links a span {{ display: flex; align-items: center; gap: 8px; }}
.links b {{ min-width: 0; color: var(--link); font-weight: 600; line-height: 1.3; overflow-wrap: anywhere; }}
.links svg {{ flex: none; width: 15px; height: 15px; margin-left: auto; color: var(--mute); }}
.links small {{ color: var(--mute); font-size: 14px; line-height: 1.35; overflow-wrap: anywhere; }}
.source-line {{ margin: 0 0 16px; color: var(--mute); font-size: 14px; overflow-wrap: anywhere; }}
.digest {{ margin: 0 0 20px; }}
.digest > :first-child {{ margin-top: 0; }}
/* A picture, clip or sound the text draws where it names it, full width, its caption under it. */
.inline-media {{ margin: 12px 0 18px; }}
.inline-media > a {{ display: block; cursor: zoom-in; }}
.inline-media img, .inline-media video {{ display: block; width: 100%; height: auto; max-height: min(80vh, 720px);
  object-fit: contain; border-radius: 8px; background: var(--surf); }}
.inline-media video {{ background: #000000; }}
.inline-media audio {{ display: block; width: 100%; }}
.inline-media figcaption {{ margin: 6px 2px 0; color: var(--mute); font-size: 14px; line-height: 1.4; }}
.entry-fold {{ border: 1px solid var(--line); border-radius: 10px; }}
.entry-fold > summary {{ padding: 12px 14px; min-height: 44px; cursor: pointer; font-weight: 600; }}
.entry-fold > summary:hover {{ background: var(--surf); border-radius: 9px; }}
.entry-fold > .md {{ padding: 0 14px 12px; }}
.entry-fold > .md + .md {{ margin-top: 4px; padding-top: 12px; border-top: 1px solid var(--line); }}
/* A file no text places: drawn above the answer, its name as its caption (0191). */
.unplaced {{ margin: 0 0 20px; }}
.unplaced .inline-media {{ margin: 0 0 18px; }}
.unplaced figcaption {{ overflow-wrap: anywhere; }}
.unplaced .files {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 0; }}
.frame {{ margin: 0 0 20px; }}
.frame iframe {{ display: block; width: 100%; height: 0; border: 0; background: transparent; color-scheme: light dark; overflow: hidden;
  scroll-margin-top: calc(var(--bar-h) + 12px); }}
.frame p {{ margin: 6px 0 0; color: var(--mute); font-size: 14px; }}
.frame p.frame-fail {{ margin: 0 0 6px; color: var(--ink); overflow-wrap: anywhere; }}
.frame-fail a {{ color: var(--link); }}
fieldset {{ border: 0; margin: 0; padding: 0; min-width: 0; }}
legend {{ padding: 0; margin: 0 0 4px; font-weight: 600; }}
.opt {{ display: flex; align-items: center; gap: 12px; min-height: 52px; padding: 8px 0; border-bottom: 1px solid var(--line); cursor: pointer; }}
.opt:last-of-type {{ border-bottom: 0; }}
.opt input {{ flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--accent); }}
.opt span {{ flex: 1; }}
.opt small {{ display: block; color: var(--mute); font-size: 14px; }}
.opt em {{ flex: none; font-style: normal; font-size: 14px; font-weight: 600; color: var(--blue-i); }}
.field {{ display: block; width: 100%; min-height: 48px; margin: 8px 0 12px; padding: 12px 14px; border: 1px solid var(--field);
  border-radius: 10px; background: var(--bg); line-height: 1.4; }}
textarea.field {{ min-height: 112px; resize: vertical; }}
/* The answer's comment starts near one line's height and grows with its text (the script does it where the browser cannot). */
textarea.comment {{ min-height: 72px; max-height: 60vh; field-sizing: content; }}
.field::placeholder {{ color: var(--mute); opacity: 1; }}
.field:focus {{ outline: 2px solid var(--accent); outline-offset: -1px; border-color: var(--accent); }}
fieldset:disabled .field {{ background: var(--surf); color: var(--mute); cursor: not-allowed; }}
fieldset:disabled .opt, fieldset:disabled legend {{ color: var(--mute); cursor: not-allowed; }}
.pair {{ display: flex; gap: 8px; }} .pair .btn {{ flex: 1; min-height: 50px; }}
.clarify {{ flex-wrap: wrap; margin-top: 8px; }}
/* Sized by their words, so "Ask follow up" keeps to one line on a phone. */
.clarify .btn {{ flex: 1 1 auto; padding: 0 10px; white-space: nowrap; }}
/* With no answer form on the page, Ask follow up stands alone and needs no full row on a wide screen. */
.clarify.alone {{ margin: 0 0 20px; }}
@media (min-width: 600px) {{ .clarify.alone .btn {{ flex: none; min-width: 200px; }} }}
.answered {{ margin: 0 0 20px; padding: 14px 16px; border-radius: 12px; background: var(--surf); }}
.answered h2 {{ margin: 0 0 2px; color: var(--grey-i); font-size: 14px; font-weight: 600; }}
.answered b {{ display: block; font-size: 17px; }}
.answered p {{ margin: 6px 0 0; color: var(--grey-i); font-size: 15px; }}
.answered .said, .msg .said {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
.answered .status {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; margin-top: 10px; }}
.answered .status .chip {{ white-space: normal; line-height: 1.3; padding-block: 4px; }}
.sent {{ display: inline-flex; align-items: center; gap: 6px; font-weight: 600; color: var(--grey-i); }}
.sent.delivered {{ color: var(--green-i); }}
.ticks {{ flex: none; width: 17px; height: 16px; }}
.ticks .t2 {{ stroke-dasharray: 12; stroke-dashoffset: 0; }}
.landed .ticks .t2 {{ animation: tick 420ms 120ms cubic-bezier(.16, 1, .3, 1) both; }}
.answered.landed {{ animation: landed 1400ms cubic-bezier(.16, 1, .3, 1); }}
@keyframes tick {{ from {{ stroke-dashoffset: 12; }} to {{ stroke-dashoffset: 0; }} }}
@keyframes landed {{ from {{ background: var(--green-t); }} to {{ background: var(--surf); }} }}
.thread {{ display: flex; flex-direction: column; gap: 8px; margin: 24px 0 0; padding-top: 16px; border-top: 1px solid var(--line); }}
.thread h2 {{ margin: 0 0 4px; font-size: 16px; }}
.msg {{ max-width: 85%; padding: 8px 12px; border-radius: 16px; background: var(--surf); }}
.msg.me {{ align-self: flex-end; background: var(--me); border-bottom-right-radius: 4px; }}
.msg.agent {{ align-self: flex-start; border-bottom-left-radius: 4px; }}
.msg small {{ display: block; margin-top: 2px; color: var(--mute); font-size: 13px; }}
.msg time {{ display: block; margin-top: 2px; color: var(--grey-i); font-size: 12px; text-align: right; font-variant-numeric: tabular-nums; }}
.msg.me time {{ color: var(--blue-i); }}
.msg .when {{ display: flex; align-items: center; justify-content: flex-end; gap: 4px; margin-top: 2px; }}
.msg .when time {{ margin: 0; }}
.msg.me .ticks {{ color: var(--blue-i); width: 15px; height: 14px; }}
.review-saved {{ margin: -8px 0 16px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--mute); font-size: 14px; }}
dialog.review {{ border: 0; border-radius: 16px; padding: 0; background: var(--bg); color: var(--ink);
  width: min(32rem, calc(100vw - 24px)); max-width: calc(100vw - 24px); margin: auto; }}
dialog.review::backdrop {{ background: rgba(0, 0, 0, .45); }}
dialog.review form {{ display: flex; flex-direction: column; gap: 12px; padding: 20px; }}
dialog.review h2 {{ margin: 0; font-size: 18px; }}
dialog.review p.hint {{ margin: 0; color: var(--mute); font-size: 14px; }}
dialog.review .group {{ display: flex; flex-direction: column; gap: 8px; margin: 0; }}
dialog.review .group p {{ margin: 0; font-weight: 600; }}
dialog.review label.opt {{ display: flex; gap: 8px; align-items: flex-start; min-height: 32px; }}
dialog.review textarea {{ min-height: 96px; }}
dialog.review menu {{ display: flex; gap: 8px; justify-content: flex-end; margin: 0; padding: 0; }}
dialog.review menu .btn {{ min-height: 44px; }}
dialog.review menu .btn.primary {{ width: auto; }}
.art-chip {{ display: inline-flex; align-items: center; gap: 8px; min-height: 44px; max-width: 100%; padding: 6px 12px;
  border-radius: 10px; background: var(--surf); color: var(--ink); text-decoration: none; font-weight: 550; }}
.art-chip:hover {{ background: var(--line); }}
.art-chip svg {{ flex: none; width: 16px; height: 16px; color: var(--link); }}
.art-chip span {{ min-width: 0; overflow-wrap: anywhere; }}
.art-chip small {{ flex: none; color: var(--mute); font-size: 13px; font-weight: 400; font-variant-numeric: tabular-nums; }}
.sum .art-chip {{ background: var(--bg); }}
.art-missing {{ color: var(--mute); }}
dialog.viewer {{ border: 0; border-radius: 16px; padding: 0; background: var(--bg); color: var(--ink);
  width: min(46rem, calc(100vw - 24px)); max-width: calc(100vw - 24px); max-height: min(85dvh, 760px); margin: auto; }}
dialog.viewer[open] {{ display: flex; flex-direction: column; }}
dialog.viewer::backdrop {{ background: rgba(0, 0, 0, .45); }}
.viewer-head {{ flex: none; display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 12px 16px; border-bottom: 1px solid var(--line); }}
.viewer-meta {{ min-width: 0; flex: 1; }}
.viewer-name {{ margin: 0; font: 600 15px/1.3 ui-monospace, SFMono-Regular, Menlo, monospace; overflow-wrap: anywhere; }}
.viewer-info {{ display: block; margin-top: 2px; color: var(--mute); font-size: 13px; font-variant-numeric: tabular-nums; }}
.viewer-close {{ flex: none; min-height: 44px; }}
.viewer-body {{ flex: 1; min-height: 0; overflow: auto; padding: 14px 16px; -webkit-overflow-scrolling: touch; }}
.viewer-body .viewer-note {{ margin: 0 0 12px; }}
.viewer-text {{ margin: 0; font: 14px/1.55 ui-monospace, SFMono-Regular, Menlo, monospace; white-space: pre-wrap;
  overflow-wrap: anywhere; tab-size: 4; }}
.viewer-open {{ flex: none; display: inline-flex; align-items: center; min-height: 44px; padding: 0 4px; color: var(--link);
  font-size: 14px; font-weight: 550; }}
dialog.viewer.is-image {{ width: min(1400px, calc(100vw - 24px)); max-height: calc(100dvh - 24px); }}
.viewer-pic {{ margin: 0; }}
.viewer-pic img {{ display: block; max-width: none; height: auto; margin: 0 auto; background: #ffffff; cursor: zoom-out;
  box-shadow: 0 0 0 1px var(--line); }}
.viewer-pic.fit img {{ max-width: 100%; cursor: zoom-in; }}
@media (max-width: 599px) {{
  dialog.viewer {{ width: calc(100vw - 16px); max-width: calc(100vw - 16px); max-height: calc(100dvh - 24px); }}
}}
.crumbs ol {{ display: flex; flex-wrap: wrap; gap: 2px 6px; margin: 0 0 6px; padding: 0; list-style: none;
  color: var(--mute); font-size: 14px; line-height: 1.4; }}
.crumbs li + li::before {{ content: "›"; margin-right: 6px; }}
.ontopic {{ margin: 24px 0 0; padding-top: 16px; border-top: 1px solid var(--line); }}
.ontopic h2 {{ margin: 0 0 4px; font-size: 16px; }}
.ontopic ul {{ list-style: none; margin: 0; padding: 0; }}
.ontopic a {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 48px; padding: 8px 0;
  border-bottom: 1px solid var(--line); color: inherit; text-decoration: none; }}
.ontopic li:last-child a {{ border-bottom: 0; }}
.ontopic a:hover b {{ text-decoration: underline; }}
.ontopic b {{ min-width: 0; font-weight: 550; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.ontopic .end {{ flex: none; display: flex; align-items: center; gap: 8px; }}
.ontopic time {{ color: var(--mute); font-size: 13px; font-variant-numeric: tabular-nums; }}
.tree {{ list-style: none; margin: 0 -16px; padding: 0; }}
.tree ul, .tree ol {{ list-style: none; margin: 0; padding: 0; }}
.tree > .node {{ border-bottom: 1px solid var(--line); }}
.node summary {{ display: grid; grid-template-columns: 20px minmax(0, 1fr) auto; grid-template-areas: "tw title time" ". meta meta" ". chips chips";
  column-gap: 8px; row-gap: 2px; align-items: center; min-height: 56px; padding: 10px 16px; list-style: none; cursor: pointer; }}
.node summary::-webkit-details-marker {{ display: none; }}
.node summary:hover {{ background: var(--surf); }}
.node .tw {{ grid-area: tw; width: 18px; height: 18px; color: var(--mute); transition: transform 120ms ease-out; }}
.node details[open] > summary .tw {{ transform: rotate(90deg); }}
.node summary b {{ grid-area: title; min-width: 0; font-weight: 600; overflow: hidden;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }}
.node.topic > details > summary {{ min-height: 48px; }}
.node.topic > details > summary b {{ font-weight: 550; }}
.node summary time {{ grid-area: time; color: var(--mute); font-size: 13px; font-variant-numeric: tabular-nums; white-space: nowrap; }}
.node summary small {{ grid-area: meta; min-width: 0; color: var(--mute); font-size: 14px; }}
.node summary .chips {{ grid-area: chips; display: flex; flex-wrap: wrap; gap: 6px; margin-top: 2px; }}
.node summary .chips:empty {{ display: none; }}
.deep {{ margin-right: 6px; color: var(--mute); font-size: 13px; font-weight: 600; }}
.tree > .node > details > .nbody {{ padding-bottom: 8px; }}
.tree .kids {{ padding-left: 16px; }}
.tree .kids.flat {{ padding-left: 0; }}
.tree .sess {{ margin: 0 16px 8px 44px; }}
.sess li {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; padding: 4px 0; color: var(--mute); font-size: 14px; }}
.cmd {{ flex: 1 1 100%; min-width: 0; overflow-x: auto; padding: 8px 10px; border-radius: 8px; background: var(--surf); color: var(--ink);
  font: 13px ui-monospace, SFMono-Regular, Menlo, monospace; white-space: nowrap; -webkit-user-select: all; user-select: all; }}
.tree .tl {{ margin: 0 16px 8px 44px; border-left: 2px solid var(--line); }}
.tl li {{ display: flex; align-items: baseline; justify-content: space-between; gap: 12px; min-height: 32px; padding: 6px 0 6px 12px; font-size: 14px; }}
.tl li.go {{ padding-block: 0; }}
.tl li > span, .tl a > span {{ min-width: 0; }}
.tl a {{ flex: 1; display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 44px; color: inherit; text-decoration: none; }}
.tl a .tx {{ color: var(--link); }}
.tl a:hover .tx {{ text-decoration: underline; }}
.tl b {{ font-weight: 600; }}
.tl .via {{ color: var(--mute); }}
.tl time {{ flex: none; color: var(--mute); font-size: 13px; font-variant-numeric: tabular-nums; }}
.more {{ margin: 16px 0 0; }}
.more .btn {{ color: var(--ink); }}
@media (min-width: 760px) {{ .tree {{ margin: 0; border-top: 1px solid var(--line); }} }}
#stale {{ position: fixed; left: 50%; bottom: 20px; z-index: 3; transform: translateX(-50%); margin: 0; padding: 10px 16px;
  border-radius: 20px; background: var(--ink); color: var(--bg); box-shadow: 0 4px 16px rgba(0,0,0,.18); white-space: nowrap; }}
#stale a {{ color: inherit; font-weight: 650; }}
@media (min-width: 760px) {{
  .row {{ grid-template-areas: "av title time" "av meta chips"; }}
  .row.has-ctx {{ grid-template-areas: "av ctx ctx" "av title time" "av meta chips"; }}
  .row.has-sg {{ grid-template-areas: "av title time" "av sg sg" "av meta chips"; }}
  .row.has-ctx.has-sg {{ grid-template-areas: "av ctx ctx" "av title time" "av sg sg" "av meta chips"; }}
  .row .chips {{ justify-content: flex-end; margin-top: 0; }}
  .list {{ margin: 0; border-top: 1px solid var(--line); }}
  .day h2 {{ margin: 0; padding-inline: 0; }}
  .grp h2 {{ margin: 0; padding-inline: 0; }}
  .grp h3 {{ margin: 0; padding-inline: 16px 0; }}
  .actions {{ margin: 0; padding-inline: 0; }}
  .title {{ font-size: 26px; }}
}}
.pane {{ display: none; }}
/* Entry view: use the full viewport. Markdown keeps a reading measure; the agent frame can use the column. */
.pane-resize {{ display: none; }}
@media (min-width: 1100px) {{
  :root {{ --bar-h: 57px; }}
  .bar-in {{ grid-template-columns: auto minmax(0, 1fr) auto; grid-template-rows: 56px;
    grid-template-areas: "lead tabs tools"; column-gap: 16px; }}
  .split .bar-in {{ max-width: none; }}
  .bar .tabs {{ margin: 0; padding: 4px 0; mask-image: none; -webkit-mask-image: none; }}
  /* One row shares its width with the tabs: a shorter picker keeps all view pills clear at 1100px. */
  .proj select {{ max-width: 180px; }}
  .split-body {{ display: grid; grid-template-columns: var(--pane-w, 300px) minmax(0, 1fr); max-width: none; margin: 0; min-height: calc(100vh - var(--bar-h)); }}
  .split.pane-collapsed .split-body {{ grid-template-columns: minmax(0, 1fr); }}
  .pane {{ display: block; position: sticky; top: var(--bar-h); height: calc(100vh - var(--bar-h)); overflow-y: auto; border-right: 1px solid var(--line); }}
  .split.pane-collapsed .pane {{ display: none; }}
  .split-body {{ position: relative; }}
  .pane-resize {{
    display: block; position: absolute; top: 0; bottom: 0; left: var(--pane-w, 300px);
    width: 8px; margin-left: -4px; z-index: 2; cursor: col-resize; border: 0; padding: 0; background: transparent;
  }}
  .split.pane-collapsed .pane-resize {{ display: none; }}
  .split.pane-resizing, .split.pane-resizing * {{ cursor: col-resize; user-select: none; }}
  .split.pane-resizing .pane-resize {{ background: var(--accent); opacity: .35; }}
  .pane .list {{ margin: 0; border-top: 0; }}
  .pane .row {{ grid-template-areas: "av title time" "av meta meta" "av chips chips"; padding-left: 16px; }}
  .pane .row.has-ctx {{ grid-template-areas: "av ctx ctx" "av title time" "av meta meta" "av chips chips"; }}
  .pane .row.has-sg {{ grid-template-areas: "av title time" "av sg sg" "av meta meta" "av chips chips"; }}
  .pane .row.has-ctx.has-sg {{ grid-template-areas: "av ctx ctx" "av title time" "av sg sg" "av meta meta" "av chips chips"; }}
  .pane .row .chips {{ justify-content: flex-start; margin-top: 4px; }}
  .pane .row[aria-current="page"] {{ background: var(--line); }}
  .pane .row[aria-current="page"] .kb {{ box-shadow: 0 0 0 2px var(--line); }}
  .split-body main {{ max-width: none; width: 100%; margin: 0; padding: 24px clamp(16px, 3vw, 48px) 48px; }}
}}
/* Below the split breakpoint the list is a drawer over the entry (tablet + phone). */
@media (max-width: 1099px) {{
  .split .bar-in {{ max-width: none; }}
  .split .pane {{
    display: none; position: fixed; z-index: 4; top: var(--bar-h); left: 0; bottom: 0;
    width: min(360px, 92vw); max-width: 100%; background: var(--bg); border-right: 1px solid var(--line);
    overflow-y: auto; box-shadow: 8px 0 24px rgb(0 0 0 / .14);
    padding-bottom: env(safe-area-inset-bottom);
  }}
  .split.pane-open .pane {{ display: block; }}
  .split.pane-open .pane-scrim {{
    display: block; position: fixed; z-index: 3; inset: var(--bar-h) 0 0 0; border: 0; padding: 0;
    background: rgb(0 0 0 / .35); cursor: pointer;
  }}
  .split-body main {{ max-width: none; width: 100%; margin: 0; padding: 16px max(16px, env(safe-area-inset-right)) 48px max(16px, env(safe-area-inset-left)); }}
  .split .pane .list {{ margin: 0; }}
}}
/* A narrow entry bar holds Back, the project picker, Filters, List and Next: below 640px the count and the
   List label give way, so the picker keeps room for a name. Below 480px (a phone) the picker gives way too.
   It is on the feed's bar, and the entry's list still follows the project it picked. */
@media (max-width: 639px) {{
  .split .bar .since, .split .pane-toggle .lg {{ display: none; }}
  .split .pane-toggle {{ padding: 0 9px; }}
  /* Filters, List, "…" and Next sit 8px apart, like the tab pills, so the picker keeps 120px at 480px. */
  .split .bar .tools {{ gap: 8px; }}
}}
@media (max-width: 479px) {{
  .split .bar .proj {{ display: none; }}
}}
/* A phone's entry page: no view pills (Back returns to the view), so the bar is one row; Send sticks to the
   bottom once the options are on screen, on a Paper White tray with a top hairline like the batch tray. */
@media (max-width: 759px) {{
  .entry {{ --bar-h: 57px; }}
  .entry .bar .tabs {{ display: none; }}
  form .send {{ position: sticky; bottom: 0; z-index: 1; margin: 0 -16px; padding: 10px 16px calc(10px + env(safe-area-inset-bottom));
    background: var(--bg); border-top: 1px solid var(--line); }}
  body:has(form .send) #stale {{ bottom: calc(90px + env(safe-area-inset-bottom)); }}
}}
@media (prefers-reduced-motion: reduce) {{
  .btn:active, .copy-id:active {{ transform: none; }}
  .btn.busy::after, .improve-status .spin {{ animation: none; border-right-color: currentColor; }}
  .landed .ticks .t2, .answered.landed {{ animation: none; }}
  .node .tw {{ transition: none; }}
}}
/* A change under review (change_view.py): the header on its entry and the diff page. */
.chg {{ display: grid; gap: 8px; margin: 0 0 16px; padding: 12px 14px; border: 1px solid var(--line); border-radius: 12px; }}
.chg p {{ margin: 0; }}
.chg code, .chg-h code, .chg-commits code, .chg-files code, .df-path, .cmt-list code {{
  font: 14px ui-monospace, SFMono-Regular, Menlo, monospace; overflow-wrap: anywhere; }}
.chg-item {{ font-weight: 600; }}
.chg-filed {{ color: var(--mute); font-weight: 400; }}
.chg-tree {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
.chg-tree code {{ min-width: 0; }}
.chg-removed {{ color: var(--mute); }}
.chg-stats {{ color: var(--mute); font-size: 14px; font-variant-numeric: tabular-nums; }}
.chg-gone {{ margin: 0; }}
.add-n {{ color: var(--green-i); font-variant-numeric: tabular-nums; }}
.del-n {{ color: var(--red-i); font-variant-numeric: tabular-nums; }}
.chg-h {{ margin: 20px 0 8px; font-size: 17px; line-height: 1.3; }}
.chg-commits, .chg-files {{ list-style: none; margin: 0 0 16px; padding: 0; border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }}
.chg-commits li, .chg-files li {{ display: flex; align-items: baseline; gap: 8px; min-width: 0; padding: 10px 12px; border-top: 1px solid var(--line); }}
.chg-commits li:first-child, .chg-files li:first-child {{ border-top: 0; }}
.chg-files a {{ flex: 1; min-width: 0; }}
.chg-ago {{ flex: none; color: var(--mute); font-size: 14px; }}
/* The Commits tab's rows, each a link to its commit's diff, and the row above that diff that steps
   between the commits (0195). */
.crows li {{ display: block; padding: 0; }}
.crow {{ display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; min-height: 44px; padding: 11px 12px;
  color: var(--ink); text-decoration: none; }}
.crow:hover {{ background: var(--surf); }}
.crow code {{ flex: none; color: var(--mute); }}
.crow-s {{ flex: 1 1 16em; min-width: 0; font-weight: 550; overflow-wrap: anywhere; }}
.crow-m {{ flex: none; color: var(--mute); font-size: 14px; font-variant-numeric: tabular-nums; }}
.cnav {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin: 0 0 4px; }}
.cnav svg {{ flex: none; width: 18px; height: 18px; }}
.cnav-all {{ display: inline-flex; align-items: center; gap: 4px; min-height: 44px; }}
.cnav-pos {{ margin-right: auto; color: var(--mute); font-size: 14px; font-variant-numeric: tabular-nums; }}
.cnav-step {{ gap: 6px; padding: 0 12px; }}
.cnav-step[aria-disabled="true"] {{ color: var(--mute); opacity: .55; cursor: default; }}
.cnav-step[aria-disabled="true"]:hover {{ background: none; }}
.df {{ margin: 0 0 16px; border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }}
.df > summary {{ display: flex; align-items: center; gap: 8px; min-height: 44px; padding: 8px 12px; background: var(--surf); cursor: pointer; }}
.df-path {{ flex: 1; min-width: 0; }}
.df-st {{ color: var(--mute); }}
.df-n {{ flex: none; font-size: 14px; }}
.df-note {{ margin: 0; padding: 12px; color: var(--mute); }}
.df-code {{ overflow-x: auto; }}
.dt {{ min-width: 100%; border-collapse: collapse; font: 13px/1.55 ui-monospace, SFMono-Regular, Menlo, monospace; }}
.dt td {{ padding: 0 8px; vertical-align: top; }}
.dt .no {{ width: 1%; min-width: 48px; padding: 0 6px; text-align: right; color: var(--mute); font-variant-numeric: tabular-nums; user-select: none; }}
.dt .sg {{ width: 1%; padding: 0 4px; text-align: center; user-select: none; }}
.dt .tx {{ white-space: pre; overflow-wrap: normal; }}
.dt.prose {{ width: 100%; }}
.dt.prose .tx {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
.ln.del {{ background: var(--red-t); }}
.ln.add {{ background: var(--green-t); }}
.ln.del .sg {{ color: var(--red-i); }}
.ln.add .sg {{ color: var(--green-i); }}
.ln del {{ background: rgb(220 38 38 / .28); color: inherit; text-decoration: none; border-radius: 2px; }}
.ln ins {{ background: rgb(22 163 74 / .3); color: inherit; text-decoration: none; border-radius: 2px; }}
.ln.sel > td {{ background-image: linear-gradient(rgb(37 99 235 / .2), rgb(37 99 235 / .2)); }}
.noeol {{ color: var(--mute); }}
.lno {{ width: 100%; min-height: 20px; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: right; cursor: pointer; }}
.lno:hover {{ color: var(--link); text-decoration: underline; }}
.hk td {{ padding: 4px 8px; background: var(--surf); color: var(--mute); white-space: pre; }}
.fold {{ display: block; width: 100%; min-height: 36px; padding: 6px 12px; border: 0; background: var(--surf); color: var(--link);
  font: 14px system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; text-align: left; cursor: pointer; }}
/* A comment box or card sits in the table, so it is kept to the visible width and pinned left. */
.cbox > td, .cmt > td {{ padding: 8px; background: var(--bg); white-space: normal; }}
.cbox-in, .cmt-in {{ position: sticky; left: 8px; display: grid; gap: 8px; max-width: calc(min(100vw, var(--col)) - 52px);
  padding: 12px; border: 1px solid var(--line); border-radius: 10px; background: var(--pop);
  font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
.cbox-in p, .cmt-in p {{ margin: 0; }}
.cbox-at, .cmt-at {{ font: 13px ui-monospace, SFMono-Regular, Menlo, monospace; color: var(--mute); }}
.cmt-tx {{ white-space: pre-wrap; }}
.cmt-block {{ margin: 0 0 12px; }}
.cmt-h {{ margin: 0 0 6px; font-weight: 600; }}
.cmt-list {{ margin: 0 0 12px; padding-left: 20px; }}
.cmt-list li {{ margin: 0 0 4px; }}
.chg-answer {{ margin-top: 24px; }}
/* The entry's Entry and Changes tabs (0194): an underline row, so they read apart from the bar's view pills. */
.etabs {{ display: flex; gap: 4px; margin: 4px 0 20px; border-bottom: 1px solid var(--line); }}
.etabs a {{ display: inline-flex; align-items: center; gap: 8px; min-height: 44px; margin-bottom: -1px; padding: 0 12px;
  border-bottom: 2px solid transparent; color: var(--mute); font-size: 15px; font-weight: 550; text-decoration: none; }}
.etabs a:hover {{ color: var(--ink); }}
.etabs a[aria-current="page"] {{ border-bottom-color: var(--accent); color: var(--ink); }}
.etab-n {{ min-width: 22px; padding: 1px 7px; border-radius: 11px; background: var(--surf); color: var(--mute);
  font-size: 13px; font-weight: 600; text-align: center; font-variant-numeric: tabular-nums; }}
/* The Changes tab's layout switch, its file tree and the side-by-side table (0193). The switch shows
   from 900px, where two columns of code fit; the tree from 1100px, where the tab takes up to 1600px for it. */
.df {{ scroll-margin-top: calc(var(--bar-h) + 12px); }}
.chg-viewbar {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; margin: 20px 0 12px; }}
.chg-viewbar .chg-h {{ flex: 1 1 auto; min-width: 0; margin: 0; }}
.chg-tools {{ display: none; align-items: center; gap: 8px; }}
.dview {{ display: inline-flex; gap: 2px; padding: 2px; border-radius: 20px; background: var(--surf); }}
.dview a, .ft-toggle {{ position: relative; display: inline-flex; align-items: center; min-height: 36px; border-radius: 18px;
  color: var(--ink); font-size: 15px; font-weight: 600; text-decoration: none; }}
.dview a {{ padding: 0 14px; }}
.dview a::after, .ft-toggle::after {{ content: ""; position: absolute; inset: -4px 0; }}
.dview a:hover {{ background: var(--line); }}
.dview a[aria-current="true"] {{ background: var(--accent); color: #fff; }}
.ft-toggle {{ display: none; gap: 6px; padding: 0 12px; background: var(--surf); }}
.ft-toggle svg {{ width: 18px; height: 18px; }}
.ft-toggle:hover {{ background: var(--line); }}
.ft-toggle[aria-expanded="true"] {{ background: var(--blue-t); color: var(--blue-i); }}
.ftree, .dt.sbs {{ display: none; }}
.dt.sbs .c-no {{ width: 52px; }}
.dt.sbs .c-sg {{ width: 20px; }}
.dt.sbs .tx {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
.dt.sbs td.del {{ background: var(--red-t); }}
.dt.sbs td.add {{ background: var(--green-t); }}
.dt.sbs td.nil {{ background: var(--surf); }}
.dt.sbs .sg.del {{ color: var(--red-i); }}
.dt.sbs .sg.add {{ color: var(--green-i); }}
.dt.sbs td.no.n, .dt.sbs td.gap + td, .dt.sbs td.o + td.gap {{ border-left: 1px solid var(--line); }}
.dt.sbs .ln.sel > td {{ background-image: none; }}
.dt.sbs .ln.sel-old > td.o, .dt.sbs .ln.sel-new > td.n {{ background-image: linear-gradient(rgb(37 99 235 / .2), rgb(37 99 235 / .2)); }}
.dt.sbs .cbox-in, .dt.sbs .cmt-in {{ position: static; max-width: none; }}
.ft-h {{ margin: 0 0 6px; padding: 0 8px; color: var(--mute); font-size: 14px; font-weight: 600; }}
.ft {{ list-style: none; margin: 0; padding: 0; }}
.ft .ft {{ padding-left: 14px; }}
.ft summary, .ft-file a {{ display: flex; align-items: center; min-height: 32px; border-radius: 8px;
  font: 13px ui-monospace, SFMono-Regular, Menlo, monospace; }}
.ft summary {{ gap: 4px; padding: 0 8px 0 2px; color: var(--mute); cursor: pointer; list-style: none; }}
.ft summary::-webkit-details-marker {{ display: none; }}
.ft summary .tw {{ flex: none; width: 16px; height: 16px; transition: transform .15s ease-out; }}
.ft details[open] > summary .tw {{ transform: rotate(90deg); }}
.ft-file a {{ gap: 8px; padding: 0 8px 0 22px; color: var(--ink); text-decoration: none; }}
.ft summary:hover, .ft-file a:hover {{ background: var(--surf); }}
.ft-file a.on {{ background: var(--blue-t); color: var(--blue-i); }}
.ft-name {{ flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.ft-n {{ flex: none; font-size: 12px; }}
@media (pointer: coarse) {{ .ft summary, .ft-file a {{ min-height: 44px; }} }}
@media (prefers-reduced-motion: reduce) {{ .ft summary .tw {{ transition: none; }} }}
@media (min-width: 900px) {{
  .chg-tools {{ display: inline-flex; }}
  .df-code.both .dt.uni {{ display: none; }}
  .dt.sbs {{ display: table; width: 100%; table-layout: fixed; }}
}}
@media (min-width: 1100px) {{
  .chg-tab .split-body main {{ max-width: 1600px; margin: 0 auto; }}
  .chg-body {{ display: grid; grid-template-columns: 260px minmax(0, 1fr); gap: 24px; align-items: start; }}
  .chg-body.ft-off {{ grid-template-columns: minmax(0, 1fr); }}
  .ftree {{ display: block; position: sticky; top: calc(var(--bar-h) + 12px); max-height: calc(100vh - var(--bar-h) - 24px);
    overflow-y: auto; padding: 4px 8px 8px 0; border-right: 1px solid var(--line); }}
  .ft-off .ftree, .chg-body:not(.ft-off) .chg-flist {{ display: none; }}
  .ft-toggle {{ display: inline-flex; }}
}}
</style>
</head>
<body{body}>
"""

# A reload on every store change used to wipe a half-typed answer, and to start a paused video again.
# An entry page reloads only for its own entry's change, and once the visitor has touched a field, played
# something or used the frame it offers that reload instead of forcing it. Another entry's change only
# refreshes, in place, what the page shows of the others.
# Opening an unread post marks it read, which is a store change: the page being
# left must stop listening first, or its reload cancels the navigation.
_SCRIPT = """<p id="stale" role="status" hidden>This page changed. <a href="">Reload</a></p>
<span id="copy-status" class="sr-only" role="status"></span>
<script>
const es = new EventSource("/events");
let open = false, dirty = false, leaving = false, frameUsed = false;
document.documentElement.classList.add("js");
document.addEventListener("input", () => { dirty = true; });
// A clip in the text, played or moved: a reload would put it back at its start. Media events do not bubble.
["play", "seeking"].forEach((type) => document.addEventListener(type, () => { dirty = true; }, true));
// Toggling a Topics branch or Runs group counts as touching the page: a reload would fold it back.
// A click, not the toggle event: the browser fires toggle for every open branch on load. Enter and Space click too.
document.addEventListener("click", (e) => { if (e.target.closest(".tree summary, .activity-group summary")) dirty = true; });
// A /topics#<id> link opens that topic's branch: every fold above it, then scrolls to it. Not a touch, so no dirty.
// A malformed fragment (#%E0) makes decodeURIComponent throw; it must not stop the rest of this script.
let target = null;
try { target = document.getElementById(decodeURIComponent(location.hash.slice(1))); } catch (e) {}
if (target && target.closest(".tree")) {
  for (let d = target.closest("details"); d; d = d.parentElement.closest("details")) d.open = true;
  target.scrollIntoView({ block: "start" });
  // Drop the fragment once used, or every live reload would jump back to it.
  history.replaceState(null, "", location.pathname + location.search);
}
// Filters apply as soon as one changes; the panel closes on Escape or a click outside it.
// So does the bar's project picker.
document.querySelectorAll(".filt select, .proj select, .toolbar select").forEach((el) => el.addEventListener("change", () => el.form.requestSubmit()));
const filt = document.querySelector(".filt");
// J presses Next (or Finish), K goes back to the inbox and E dismisses, unless a field or dialog has the keys.
document.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey || document.querySelector("dialog[open]") || e.target.closest("input, textarea, select, [contenteditable]")) return;
  const keys = { j: "a.step", k: "a.back", e: "[data-dismiss]" };
  const to = keys[e.key] ? document.querySelector(keys[e.key]) : null;
  if (to) { e.preventDefault(); to.click(); }
});
// The entry's "…" menu closes the same way as the filters panel.
const more = document.querySelector(".bar .more-menu");
[filt, more].forEach((pop) => {
  if (!pop) return;
  document.addEventListener("click", (e) => { if (pop.open && !pop.contains(e.target)) pop.open = false; });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && pop.open) { pop.open = false; pop.querySelector("summary").focus(); }
  });
});
addEventListener("beforeunload", () => { leaving = true; es.close(); });
// Answer and follow-up posts navigate away. Show progress on the clicked button and ignore a second click.
// Do not disable it: a disabled submitter drops its name and value from the post.
const impSplit = document.querySelector(".improve-split");
const impToggle = impSplit && impSplit.querySelector("[data-improve-menu]");
const impMenu = impSplit && impSplit.querySelector(".improve-menu");
const closeImpMenu = () => {
  if (!impMenu || !impToggle) return;
  impMenu.hidden = true;
  impToggle.setAttribute("aria-expanded", "false");
};
if (impToggle && impMenu) {
  impToggle.addEventListener("click", (e) => {
    e.stopPropagation();
    const next = impMenu.hidden;
    impMenu.hidden = !next;
    impToggle.setAttribute("aria-expanded", String(next));
  });
  document.addEventListener("click", (e) => {
    if (!impMenu.hidden && !impSplit.contains(e.target)) closeImpMenu();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !impMenu.hidden) { closeImpMenu(); impToggle.focus(); }
  });
}
// The entry's dialogs. A button in a menu closes its menu first. Closing one keeps what was typed in it.
["improve", "review", "follow"].forEach((key) => {
  const dialog = document.querySelector("dialog." + key + "-dialog");
  const opener = document.querySelector("[data-open-" + key + "]");
  if (!dialog || !opener) return;
  opener.addEventListener("click", () => {
    closeImpMenu();
    if (more) more.open = false;
    dialog.showModal();
    // The review's note is its last question, so that one starts at the top.
    const ta = key !== "review" && dialog.querySelector("textarea");
    if (ta) ta.focus();
  });
  dialog.querySelector("[data-close-" + key + "]").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });
});
// Thumbs on the summary save on the press, without leaving the page. Pressing the saved one again clears it.
// Presses are saved in order; one that fails puts back what is saved and says why.
const rate = document.querySelector(".rate");
if (rate) {
  const buttons = [...rate.querySelectorAll("button")], fail = document.querySelector(".rate-fail");
  const pressed = () => (buttons.find((b) => b.getAttribute("aria-pressed") === "true") || { value: "" }).value;
  const show = (value) => buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.value === value)));
  let saved = pressed(), queue = Promise.resolve();
  buttons.forEach((btn) => btn.addEventListener("click", () => {
    const want = pressed() === btn.value ? "" : btn.value;
    show(want);
    fail.hidden = true;
    queue = queue.then(async () => {
      try {
        const res = await fetch(rate.dataset.action, { method: "POST", body: new URLSearchParams({ rating: want, mark: rate.dataset.mark }) });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error);
        saved = data.summary_rating || "";
      } catch (err) {
        show(saved);
        fail.textContent = "Your rating was not saved. " + (err instanceof TypeError || err instanceof SyntaxError ? "Try again." : err.message);
        fail.hidden = false;
      }
    });
  }));
}
// Where the browser cannot size a textarea to its text, the comment grows here.
if (!CSS.supports("field-sizing", "content")) document.querySelectorAll("textarea.comment").forEach((el) => {
  const edge = el.offsetHeight - el.clientHeight;
  el.addEventListener("input", () => { el.style.height = "auto"; el.style.height = el.scrollHeight + edge + "px"; });
});
const viewerDialog = document.querySelector("dialog.viewer");
const viewerName = viewerDialog && viewerDialog.querySelector(".viewer-name");
const viewerInfo = viewerDialog && viewerDialog.querySelector(".viewer-info");
const viewerNote = viewerDialog && viewerDialog.querySelector(".viewer-note");
const viewerText = viewerDialog && viewerDialog.querySelector(".viewer-text");
const viewerPic = viewerDialog && viewerDialog.querySelector(".viewer-pic");
const viewerOpen = viewerDialog && viewerDialog.querySelector(".viewer-open");
const fmtSize = (n) => n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : n >= 1024 ? (n / 1024).toFixed(1) + " KB" : n + " bytes";
let viewerReq = 0;
async function openArtifact(name, href, sizeHint) {
  if (!viewerDialog || !viewerName || !viewerText) return;
  const reqId = ++viewerReq;
  const url = href || (location.pathname.replace(/\\/$/, "") + "/a/" + encodeURIComponent(name));
  viewerName.textContent = name;
  viewerInfo.textContent = Number.isFinite(sizeHint) ? fmtSize(sizeHint) : "";
  viewerNote.hidden = true;
  viewerNote.textContent = "";
  showPic(false);
  viewerText.textContent = "Loading…";
  if (!viewerDialog.open) viewerDialog.showModal();
  try {
    const resp = await fetch(url, { credentials: "same-origin" });
    if (reqId !== viewerReq) return;
    if (!resp.ok) throw new Error("Could not load file (" + resp.status + ")");
    const total = parseInt(resp.headers.get("X-Artifact-Size") || "", 10);
    const trunc = resp.headers.get("X-Artifact-Truncated") === "1";
    const body = await resp.text();
    if (reqId !== viewerReq) return;
    if (Number.isFinite(total)) viewerInfo.textContent = fmtSize(total);
    if (trunc) {
      const shownBytes = new TextEncoder().encode(body).length;
      viewerNote.textContent = "Showing the first " + fmtSize(shownBytes) + " of " + fmtSize(total) + ".";
      viewerNote.hidden = false;
    }
    viewerText.textContent = body;
  } catch (err) {
    if (reqId !== viewerReq) return;
    viewerText.textContent = "";
    viewerNote.textContent = err && err.message ? err.message : "Could not load file.";
    viewerNote.hidden = false;
  }
}
function showPic(on) {
  viewerDialog.classList.toggle("is-image", on);
  viewerText.hidden = on;
  if (viewerPic) viewerPic.hidden = !on;
  if (viewerOpen) viewerOpen.hidden = !on;
  if (!on && viewerPic) viewerPic.querySelector("img").removeAttribute("src");
}
// An image opens fitted to the window when that keeps it readable, and at its own size when fitting would
// shrink it past half (a desktop screenshot on a phone), so it can be read by scrolling. A tap switches.
let picSize = "";
const setFit = (fit) => { viewerPic.classList.toggle("fit", fit); picInfo(fit); };
const picInfo = (fit) => {
  viewerInfo.textContent = picSize + (fit ? "Fitted · tap for actual size" : "Actual size · tap to fit");
};
function openImage(name, href, sizeHint) {
  if (!viewerDialog || !viewerName || !viewerPic || !href) return;
  ++viewerReq;
  const img = viewerPic.querySelector("img");
  viewerName.textContent = name;
  picSize = Number.isFinite(sizeHint) && sizeHint > 0 ? fmtSize(sizeHint) + " · " : "";
  viewerNote.hidden = true;
  viewerNote.textContent = "";
  viewerText.textContent = "";
  setFit(true);
  img.alt = name;
  img.onerror = () => { viewerNote.textContent = "The image did not load. Try Open in new tab."; viewerNote.hidden = false; };
  img.onload = () => {
    const room = viewerDialog.querySelector(".viewer-body").clientWidth;
    setFit(!img.naturalWidth || room / img.naturalWidth >= 0.5);
  };
  img.src = href;
  viewerOpen.href = href;
  showPic(true);
  if (!viewerDialog.open) viewerDialog.showModal();
  viewerDialog.querySelector(".viewer-body").scrollTo(0, 0);
}
if (viewerDialog) {
  if (viewerPic) viewerPic.addEventListener("click", () => setFit(!viewerPic.classList.contains("fit")));
  viewerDialog.addEventListener("close", () => { if (viewerPic && !viewerPic.hidden) showPic(false); });
  viewerDialog.querySelector("[data-close-viewer]").addEventListener("click", () => viewerDialog.close());
  viewerDialog.addEventListener("click", (e) => { if (e.target === viewerDialog) viewerDialog.close(); });
  document.addEventListener("click", (e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    const pic = e.target.closest("a[data-image]");
    if (pic) {
      e.preventDefault();
      const n = parseInt(pic.dataset.imageSize || "", 10);
      openImage(pic.dataset.image, pic.href, Number.isFinite(n) ? n : NaN);
      return;
    }
    const link = e.target.closest("a[data-artifact]");
    if (!link) return;
    e.preventDefault();
    const size = parseInt(link.dataset.artifactSize || "", 10);
    openArtifact(link.dataset.artifact, link.getAttribute("href"), Number.isFinite(size) ? size : NaN);
  });
}
// The posts that leave the page for the next entry, or come back to this one.
const ENTRY_POST = /\\/e\\/[^/?]+\\/(answer|followup|dismiss|review|improve)/;
document.querySelectorAll("form").forEach((form) => {
  form.addEventListener("submit", (e) => {
    const btn = e.submitter;
    // A button that withdraws a live question asks first; a no stops the post.
    if (btn && btn.dataset.confirm && !confirm(btn.dataset.confirm)) { e.preventDefault(); return; }
    const action = (btn && btn.getAttribute("formaction")) || form.getAttribute("action") || "";
    if (!ENTRY_POST.test(action)) return;
    if (form.dataset.sending) { e.preventDefault(); return; }
    form.dataset.sending = "1";
    leaving = true;
    es.close();
    if (!btn) return;
    btn.setAttribute("aria-busy", "true");
    btn.classList.add("busy");
    btn.textContent = "Sending…";
  });
});
// A mark that showed "sent" on the last visit and "delivered" now just landed.
document.querySelectorAll("[data-ticks]").forEach((el) => {
  const key = "ib-ticks:" + el.dataset.ticks, now = el.dataset.state;
  let before = null;
  try { before = sessionStorage.getItem(key); sessionStorage.setItem(key, now); } catch (e) {}
  if (before === "sent" && now === "delivered") el.classList.add("landed");
});
// Entry list: collapsible + resizable on wide screens (remembered), drawer on narrow ones. L toggles.
(function () {
  const body = document.body;
  if (!body.classList.contains("split")) return;
  const btn = document.querySelector(".pane-toggle");
  const scrim = document.querySelector(".pane-scrim");
  const handle = document.querySelector(".pane-resize");
  const split = document.querySelector(".split-body");
  // The Changes tab keeps its own choice, hidden until List opens it, so the diff starts with the width.
  const changesTab = body.classList.contains("chg-tab");
  const key = changesTab ? "inbox-pane-changes" : "inbox-pane";
  const widthKey = "inbox-pane-w";
  const mq = window.matchMedia("(min-width: 1100px)");
  const MIN_W = 220, MAX_W = 560, DEFAULT_W = 300;
  const storedCollapsed = () => {
    try {
      const v = localStorage.getItem(key);
      return changesTab ? v !== "open" : v === "collapsed";
    } catch (e) { return changesTab; }
  };
  const storedWidth = () => {
    try {
      const n = parseInt(localStorage.getItem(widthKey) || "", 10);
      if (Number.isFinite(n)) return Math.min(MAX_W, Math.max(MIN_W, n));
    } catch (e) {}
    return DEFAULT_W;
  };
  const applyWidth = (w) => {
    if (!split) return;
    split.style.setProperty("--pane-w", w + "px");
  };
  const sync = () => {
    const wide = mq.matches;
    if (wide) {
      body.classList.toggle("pane-collapsed", storedCollapsed());
      body.classList.remove("pane-open");
      applyWidth(storedWidth());
    } else {
      body.classList.remove("pane-collapsed");
      if (split) split.style.removeProperty("--pane-w");
    }
    const open = wide ? !body.classList.contains("pane-collapsed") : body.classList.contains("pane-open");
    if (btn) {
      btn.setAttribute("aria-expanded", String(open));
      btn.title = open ? "Hide list (L)" : "Show list (L)";
    }
  };
  const toggle = () => {
    if (mq.matches) {
      const next = !body.classList.contains("pane-collapsed");
      body.classList.toggle("pane-collapsed", next);
      try { localStorage.setItem(key, next ? "collapsed" : "open"); } catch (e) {}
    } else {
      body.classList.toggle("pane-open");
    }
    sync();
  };
  if (btn) btn.addEventListener("click", toggle);
  if (scrim) scrim.addEventListener("click", () => { body.classList.remove("pane-open"); sync(); });
  if (handle && split) {
    let drag = null;
    const onMove = (e) => {
      if (!drag) return;
      const x = e.touches ? e.touches[0].clientX : e.clientX;
      const w = Math.min(MAX_W, Math.max(MIN_W, Math.round(x - split.getBoundingClientRect().left)));
      applyWidth(w);
      drag = w;
      e.preventDefault();
    };
    const onUp = () => {
      if (drag == null) return;
      try { localStorage.setItem(widthKey, String(drag)); } catch (e) {}
      body.classList.remove("pane-resizing");
      drag = null;
      removeEventListener("pointermove", onMove);
      removeEventListener("pointerup", onUp);
      removeEventListener("pointercancel", onUp);
    };
    handle.addEventListener("pointerdown", (e) => {
      if (!mq.matches || body.classList.contains("pane-collapsed")) return;
      drag = storedWidth();
      body.classList.add("pane-resizing");
      handle.setPointerCapture?.(e.pointerId);
      addEventListener("pointermove", onMove);
      addEventListener("pointerup", onUp);
      addEventListener("pointercancel", onUp);
      e.preventDefault();
    });
    handle.addEventListener("dblclick", () => {
      applyWidth(DEFAULT_W);
      try { localStorage.setItem(widthKey, String(DEFAULT_W)); } catch (e) {}
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey || document.querySelector("dialog[open]") || e.target.closest("input, textarea, select, [contenteditable]")) return;
    if (e.key === "Escape" && body.classList.contains("pane-open")) { e.preventDefault(); body.classList.remove("pane-open"); sync(); return; }
    if (e.key === "l" || e.key === "L") { e.preventDefault(); toggle(); }
  });
  mq.addEventListener("change", sync);
  sync();
})();
const frame = document.querySelector(".frame iframe");
// A frame that never reports a height is a picture that did not load (the frame host unreachable,
// blocked, or its script broken): say so and give its files as links, instead of an empty space.
const frameFail = frame && frame.parentElement.querySelector(".frame-fail");
let frameHeard = false, frameTimers = [];
function watchFrame() {
  if (!frame || !frameFail) return;
  frameTimers.forEach(clearTimeout);
  frameHeard = false;
  frameFail.hidden = true;
  frameTimers = [
    setTimeout(() => { if (!frameHeard && frame.contentWindow) frame.contentWindow.postMessage({ inbox: "measure" }, "*"); }, 2500),
    setTimeout(() => { if (!frameHeard) frameFail.hidden = false; }, 5000),
  ];
}
function reloadFrame(src) {
  frame.style.height = "";
  frame.setAttribute("src", src);
  watchFrame();
}
watchFrame();
async function fetchPage() {
  try {
    const res = await fetch(location.href);
    return res.ok ? new DOMParser().parseFromString(await res.text(), "text/html") : null;
  } catch (e) { return null; }
}
// A touched page keeps its fields, but the agent's picture and the conversation still catch up:
// a newer picture has a new src, swapped into the same frame. A frame he has used keeps its page, or a
// video he paused would start again: the toast offers the newer one.
async function catchUp() {
  if (!frame && !document.querySelector(".thread")) return;
  const page = await fetchPage();
  if (!page) return;
  const src = page.querySelector(".frame iframe");
  if (frame && !frameUsed && src && src.getAttribute("src") !== frame.getAttribute("src")) {
    if (src.dataset.images) frame.dataset.images = src.dataset.images;
    const fail = src.parentElement.querySelector(".frame-fail");
    if (fail && frameFail) frameFail.innerHTML = fail.innerHTML;
    reloadFrame(src.getAttribute("src"));
  }
  const now = document.querySelector(".thread"), next = page.querySelector(".thread");
  const form = document.querySelector('form[action*="/answer"]');
  if (next && now) now.replaceWith(next);
  // A first reply goes where the server puts the thread: after the form.
  else if (next && form) form.after(next);
}
// What an entry page shows of the other entries, and where a part it did not have yet goes.
const AROUND = {
  ".bar .tabs": null,
  ".bar a.step": null,
  "#inbox-pane .list": null,
  "main .notice.blocker": (el) => { const form = document.querySelector('form[action*="/answer"]'); if (form) form.before(el); },
  "main .ontopic": (el) => document.querySelector("main").append(el),
};
// Another entry changed: refresh those parts, one fetch at a time, so a burst of changes is one or two.
let aroundBusy = false, aroundAgain = false;
async function catchUpAround() {
  aroundAgain = true;
  if (aroundBusy) return;
  aroundBusy = true;
  while (aroundAgain && !leaving) {
    await new Promise((resolve) => setTimeout(resolve, 250));
    aroundAgain = false;
    const page = await fetchPage();
    if (!page || leaving) continue;
    // Read before the swap below takes Next out of the fetched page.
    const step = page.querySelector(".bar a.step[rel=next]");
    const nextId = step && decodeURIComponent(new URL(step.getAttribute("href"), location.href).pathname.split("/")[2]);
    for (const [part, place] of Object.entries(AROUND)) {
      const now = document.querySelector(part), next = page.querySelector(part);
      // The row the keyboard is on stays until it moves on.
      if (now && now.contains(document.activeElement)) continue;
      if (now && next) now.replaceWith(next);
      else if (now) now.remove();
      else if (next && place) place(next);
    }
    // The forms carry the entry an answer goes on to: the one Next shows.
    document.querySelectorAll("form[action], [formaction]").forEach((el) => {
      const attr = el.hasAttribute("formaction") ? "formaction" : "action", to = new URL(el.getAttribute(attr), location.href);
      if (!ENTRY_POST.test(to.pathname)) return;
      if (nextId) to.searchParams.set("next", nextId);
      else to.searchParams.delete("next");
      el.setAttribute(attr, to.pathname + to.search);
    });
  }
  aroundBusy = false;
}
if (frame) {
  // The frame says when it is used. A press inside a hosted player in it is heard by neither page, but it
  // takes the focus from this one.
  addEventListener("blur", () => { if (document.activeElement === frame) frameUsed = true; });
  // The picture shows a new screen: open it at its top, under the header. The framed page cannot do this
  // itself in iPhone Safari, which ignores its scrollIntoView(). The new screen's height arrives just after
  // the message, and a page too short to scroll that far a moment ago may now reach, so that height scrolls
  // again. A height that comes later is the same screen growing under its reader, and moves nothing.
  let topAsked = -Infinity;
  const toTop = () => frame.scrollIntoView({ block: "start" });
  addEventListener("message", (e) => {
    if (e.source !== frame.contentWindow || !e.data) return;
    // The frame reports its content height; grow the iframe so the page scrolls, not the picture.
    if (e.data.inbox === "height") {
      const h = Number(e.data.value);
      if (!Number.isFinite(h) || h <= 0) return;
      frameHeard = true;
      if (frameFail) frameFail.hidden = true;
      frame.style.height = Math.ceil(h) + "px";
      if (performance.now() - topAsked < 300) toTop();
      return;
    }
    if (e.data.inbox === "top") {
      topAsked = performance.now();
      toTop();
      return;
    }
    if (e.data.inbox === "used") {
      frameUsed = true;
      return;
    }
    // Only an image this entry has: the page builds the address itself, never from the frame's message.
    if (e.data.inbox === "image" && typeof e.data.value === "string") {
      let images = {};
      try { images = JSON.parse(frame.dataset.images || "{}"); } catch (err) { return; }
      const pic = Object.prototype.hasOwnProperty.call(images, e.data.value) ? images[e.data.value] : null;
      if (pic && pic.url) openImage(e.data.value, pic.url, Number(pic.size));
      return;
    }
    if (e.data.inbox === "artifact" && typeof e.data.value === "string") {
      openArtifact(e.data.value);
      return;
    }
    // A click on a choice inside the picture pre-selects that option and never sends: only the form answers.
    // Only this entry's frame may ask, and only for one of the options it was given.
    if (e.data.inbox !== "choice" || !frame.dataset.choices) return;
    const choices = JSON.parse(frame.dataset.choices);
    const value = String(e.data.value);
    if (!choices.includes(value)) return;
    const input = [...document.querySelectorAll('form input[name="value"]')].find((el) => el.value === value);
    if (!input || input.closest("fieldset:disabled")) return;
    input.checked = input.type === "radio" ? true : !input.checked;
    dirty = true;
  });
}
// A diff under review is never reloaded under its reader: the Changes tab always offers the reload.
const reading = document.body.classList.contains("chg-tab");
// The entry this page shows; none on the feed, which lists them all and reloads for any.
const entryId = document.body.dataset.entry;
es.onmessage = (e) => {
  if (leaving) return;
  if (!open) { open = true; return; }
  // A change names its entry. "refresh" is the stream starting again: what changed meanwhile is not known.
  if (entryId && e.data && e.data !== "refresh" && e.data !== entryId) { catchUpAround(); return; }
  if (dirty || frameUsed || reading || (filt && filt.open) || (more && more.open) || (impMenu && !impMenu.hidden) || document.querySelector("dialog[open], .entry-fold[open]")) {
    document.getElementById("stale").hidden = false;
    catchUp();
    return;
  }
  location.reload();
};
// Copy entry id with one click; fall back to selecting + execCommand("copy") on non-secure origins.
(function () {
  const timers = new WeakMap();
  const status = document.getElementById("copy-status");
  const fallbackCopy = (text, sourceEl) => {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;padding:0;border:0;font-size:16px;opacity:0";
    document.body.appendChild(ta);
    const prev = document.activeElement;
    ta.focus({ preventScroll: true });
    ta.select();
    ta.setSelectionRange(0, text.length);
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) {}
    ta.remove();
    if (!ok && sourceEl) {
      try {
        const sel = window.getSelection();
        const range = document.createRange();
        range.selectNodeContents(sourceEl);
        sel.removeAllRanges();
        sel.addRange(range);
        ok = document.execCommand("copy");
        sel.removeAllRanges();
      } catch (e) {}
    }
    if (prev && prev !== document.body && typeof prev.focus === "function") prev.focus({ preventScroll: true });
    return ok;
  };
  const showCopied = (btn, text) => {
    btn.classList.add("copied");
    clearTimeout(timers.get(btn));
    timers.set(btn, setTimeout(() => btn.classList.remove("copied"), 1500));
    if (status) status.textContent = "Copied " + text;
  };
  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".copy-id");
    if (!btn || !btn.dataset.copy) return;
    e.preventDefault();
    e.stopPropagation();
    const text = btn.dataset.copy;
    const src = btn.querySelector(".id");
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(
        () => showCopied(btn, text),
        () => { if (fallbackCopy(text, src)) showCopied(btn, text); }
      );
      return;
    }
    if (fallbackCopy(text, src)) showCopied(btn, text);
  });
})();
</script>
</body></html>
"""

_FUNNEL = (
    '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'aria-hidden="true"><path d="M3.5 6h13M6 10h8M8.5 14h3"/></svg>'
)

_CHEVRON = (
    '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true"><path d="M7.5 4.5 13 10l-5.5 5.5"/></svg>'
)

_CHEVRON_DOWN = (
    '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true"><path d="M5.5 7.5 10 12l4.5-4.5"/></svg>'
)

_CHECK = (
    '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true"><path d="M4.5 10.5 8 14l7.5-8"/></svg>'
)

_COPY_ICON = (
    '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<rect x="5.5" y="5.5" width="8" height="8" rx="1.5"/>'
    '<path d="M10.5 5.5V3.8A1.3 1.3 0 0 0 9.2 2.5H3.8A1.3 1.3 0 0 0 2.5 3.8v5.4a1.3 1.3 0 0 0 1.3 1.3h1.7"/>'
    '</svg>'
)

_COPY_OK_ICON = (
    '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M3.5 8.5 6.5 11.5 12.5 4.5"/>'
    '</svg>'
)


def _copy_id(eid: str) -> str:
    """Muted monospace entry id with one-click copy and brief 'Copied' feedback."""
    safe = _esc(eid)
    return (
        f'<button type="button" class="copy-id" data-copy="{safe}" '
        f'aria-label="Copy id {safe}" title="Copy {safe}">'
        f'<span class="id">{safe}</span>'
        f'<span class="copy-ic" aria-hidden="true">{_COPY_ICON}</span>'
        f'<span class="copy-ok" aria-hidden="true">{_COPY_OK_ICON}Copied</span>'
        f'</button>'
    )

def _back(vq: str = "") -> str:
    """Back to the feed, in the view the entry was opened from."""
    return (
        f'<a class="back" href="/{_esc(vq)}"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12.5 4.5 7 10l5.5 5.5"/></svg>Inbox</a>'
    )


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


# Agents write summary, context and detail as Markdown. Raw HTML stays escaped (html=False), and
# markdown-it drops javascript:, vbscript: and file: links. The sandboxed frame is the
# only place agent HTML runs.
_MD = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable("table").enable("strikethrough")


def _md(text: str) -> str:
    return _MD.render(text)


_FILE_ICON = (
    '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M6 3h5.5L15 6.5V17H6z"/><path d="M11 3v4h4"/></svg>'
)
_CODE_BLOCK = re.compile(r"(<pre\b[\s\S]*?</pre>|<code\b[\s\S]*?</code>)", re.IGNORECASE)
_TAG_OR_LINK = re.compile(r"(<a\b[\s\S]*?</a>|<[^>]+>)", re.IGNORECASE)
_ART_ANCHOR = re.compile(r'<a\b[^>]*\bhref="artifact:([^"]+)"[^>]*>([\s\S]*?)</a>')
_ART_PLACEHOLDER = re.compile(r"\{\{\s*artifact:([^}\s]+)\s*\}\}")
_ART_BARE = re.compile(r"\bartifact:([A-Za-z0-9][A-Za-z0-9._-]{0,99})")
_ART_MD_LINK = re.compile(r"\[([^\]]+)\]\(artifact:([^)\s]+)\)")
# `![caption](artifact:name)` as markdown-it writes it; the caption is the alt text, already escaped.
_ART_IMG = re.compile(r'<img src="artifact:([^"]+)" alt="([^"]*)"(?: title="[^"]*")? />')
_INLINE_FIGURE = re.compile(r'(<figure class="inline-media"[\s\S]*?</figure>)')
_P_BLOCK = re.compile(r"<p>([\s\S]*?)</p>")
_EDGE_BREAKS = re.compile(r"^(?:\s|<br />)+|(?:\s|<br />)+$")


def _fmt_size(n: int) -> str:
    if n >= 1048576:
        return f"{n / 1048576:.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n} bytes"


def _file_href(entry_id: str, item: dict, frame_origin: str) -> str:
    """Where a stored file opens: a text file on the page itself, any other on the frame's origin or its site."""
    if item.get("kind") == "text":
        return f"/e/{quote(entry_id)}/a/{quote(item['name'])}"
    return _media_href(entry_id, item, frame_origin)


def _artifact_anchor(entry_id: str, item: dict, inner_html: str, frame_origin: str, *, chip: bool = False) -> str:
    name = item["name"]
    if item.get("kind") == "text":
        size = int(item.get("size") or 0)
        href = _file_href(entry_id, item, frame_origin)
        if chip:
            return (
                f'<a class="art-link art-chip" href="{_esc(href)}" data-artifact="{_esc(name)}" '
                f'data-artifact-size="{size}">{_FILE_ICON}<span>{inner_html}</span>'
                f'<small>{_esc(_fmt_size(size))}</small></a>'
            )
        return (
            f'<a class="art-link" href="{_esc(href)}" data-artifact="{_esc(name)}" '
            f'data-artifact-size="{size}">{inner_html}</a>'
        )
    target = _file_href(entry_id, item, frame_origin)
    cls = ' class="art-link art-chip"' if chip else ""
    pic = ""
    if item.get("kind") == "image":
        pic = f' data-image="{_esc(name)}" data-image-size="{int(item.get("size") or 0)}"'
    return f'<a{cls} href="{_esc(target)}" target="_blank" rel="noopener"{pic}>{inner_html}</a>'


def _replace_bare_artifacts(
    segment: str, entry_id: str, by_name: dict[str, dict], frame_origin: str,
) -> str:
    if "artifact:" not in segment or not by_name:
        return segment
    out: list[str] = []
    for part in _TAG_OR_LINK.split(segment):
        if not part or part.startswith("<"):
            out.append(part)
            continue

        def bare(m: re.Match) -> str:
            name = m.group(1)
            item = by_name.get(name)
            if item is None:
                return m.group(0)
            return _artifact_anchor(entry_id, item, _esc(name), frame_origin)

        out.append(_ART_BARE.sub(bare, part))
    return "".join(out)


def _inline_media(entry_id: str, item: dict, caption: str, frame_origin: str) -> str | None:
    """An attached picture, clip or sound drawn where the text names it, its caption under it.
    caption is HTML-escaped text. None for a kind that stays a link (a text file, a hosted player)."""
    kind = item.get("kind")
    name, size = _esc(item["name"]), int(item.get("size") or 0)
    href = _esc(_media_href(entry_id, item, frame_origin))
    cap = caption or name
    if kind == "image":
        media = (
            f'<a href="{href}" target="_blank" rel="noopener" data-image="{name}" data-image-size="{size}" '
            f'title="Open {name} full size"><img src="{href}" alt="{cap}"></a>'
        )
    elif kind == "video":
        media = f'<video src="{href}" controls playsinline preload="metadata" aria-label="{cap}"></video>'
    elif kind == "audio":
        media = f'<audio src="{href}" controls preload="metadata" aria-label="{cap}"></audio>'
    else:
        return None
    return f'<figure class="inline-media">{media}<figcaption>{cap}</figcaption></figure>'


def _lift_figures(rendered: str) -> str:
    """A figure cannot sit inside a paragraph: split the paragraph around it, dropping empty halves."""
    def para(m: re.Match) -> str:
        inner = m.group(1)
        if '<figure class="inline-media"' not in inner:
            return m.group(0)
        out = []
        for i, part in enumerate(_INLINE_FIGURE.split(inner)):
            if i % 2:
                out.append(part)
                continue
            trimmed = _EDGE_BREAKS.sub("", part)
            if trimmed:
                out.append(f"<p>{trimmed}</p>")
        return "".join(out)

    return _P_BLOCK.sub(para, rendered)


def _md_with_artifacts(text: str, entry_id: str, by_name: dict[str, dict], frame_origin: str) -> str:
    rendered = _md(text)
    if "artifact:" not in rendered:
        return rendered

    def image(m: re.Match) -> str:
        name, caption = html.unescape(m.group(1)), m.group(2)
        item = by_name.get(name)
        if item is None:
            return f'<span class="art-missing">{caption} [missing artifact: {_esc(name)}]</span>'
        media = _inline_media(entry_id, item, caption, frame_origin)
        return media or _artifact_anchor(entry_id, item, caption or _esc(name), frame_origin)

    if "<img" in rendered:
        rendered = _lift_figures(_ART_IMG.sub(image, rendered))

    def anchor(m: re.Match) -> str:
        name = html.unescape(m.group(1))
        inner = m.group(2)
        item = by_name.get(name)
        if item is None:
            return f'<span class="art-missing">{inner} [missing artifact: {_esc(name)}]</span>'
        return _artifact_anchor(entry_id, item, inner, frame_origin)

    rendered = _ART_ANCHOR.sub(anchor, rendered)
    chunks: list[str] = []
    for i, chunk in enumerate(_CODE_BLOCK.split(rendered)):
        if i % 2 == 1 or "artifact:" not in chunk:
            chunks.append(chunk)
            continue

        def placeholder(m: re.Match) -> str:
            name = html.unescape(m.group(1))
            item = by_name.get(name)
            if item is None:
                return f'<span class="art-missing">[missing artifact: {_esc(name)}]</span>'
            return _artifact_anchor(entry_id, item, _esc(name), frame_origin, chip=True)

        with_placeholders = _ART_PLACEHOLDER.sub(placeholder, chunk)
        chunks.append(_replace_bare_artifacts(with_placeholders, entry_id, by_name, frame_origin))
    return "".join(chunks)


def _reply_with_artifacts(text: str, entry_id: str, by_name: dict[str, dict], frame_origin: str) -> str:
    escaped = _esc(text)
    if "artifact:" not in escaped or not by_name:
        return escaped

    def md_link(m: re.Match) -> str:
        name = html.unescape(m.group(2))
        item = by_name.get(name)
        if item is None:
            return m.group(0)
        return _artifact_anchor(entry_id, item, m.group(1), frame_origin)

    def placeholder(m: re.Match) -> str:
        name = html.unescape(m.group(1))
        item = by_name.get(name)
        if item is None:
            return m.group(0)
        return _artifact_anchor(entry_id, item, _esc(name), frame_origin, chip=True)

    out = _ART_MD_LINK.sub(md_link, escaped)
    out = _ART_PLACEHOLDER.sub(placeholder, out)
    return _replace_bare_artifacts(out, entry_id, by_name, frame_origin)


def _viewer_dialog() -> str:
    return (
        '<dialog class="viewer" aria-labelledby="viewer-title">'
        '<div class="viewer-head"><div class="viewer-meta">'
        '<h2 id="viewer-title" class="viewer-name"></h2><span class="viewer-info"></span></div>'
        '<a class="viewer-open" target="_blank" rel="noopener" hidden>Open in new tab</a>'
        '<button class="btn viewer-close" type="button" data-close-viewer>Close</button></div>'
        '<div class="viewer-body"><p class="notice warn viewer-note" role="status" hidden></p>'
        '<pre class="viewer-text"></pre><figure class="viewer-pic" hidden><img alt=""></figure></div></dialog>'
    )


def _media_href(entry_id: str, item: dict, frame_origin: str) -> str:
    if item.get("kind") == "embed":
        return (item.get("embed") or {}).get("link") or "#"
    return f"{frame_origin.rstrip('/')}{artifacts.url_for(entry_id, item)}"


def _unplaced(entry_id: str, items: list[dict], frame_origin: str) -> str:
    """The files nothing on the page places, open above the answer with their names (0191 R-4).
    A picture, clip or sound is drawn; a text file and a hosted player are a button that opens them."""
    media, files = [], []
    for item in items:
        figure = _inline_media(entry_id, item, "", frame_origin)
        if figure:
            media.append(figure)
            continue
        label = _esc(item["name"])
        if item.get("kind") == "embed":
            label = f"Open {label} on {_esc((item.get('embed') or {}).get('provider') or 'its site')}"
        files.append(_artifact_anchor(entry_id, item, label, frame_origin, chip=True))
    if files:
        media.append(f'<p class="files">{"".join(files)}</p>')
    return f'<div class="unplaced">{"".join(media)}</div>' if media else ""


def _frame_src(entry: dict, origin: str) -> str:
    """The frame's address. Its version makes a newer page a new src, which a touched page swaps in place."""
    return f"{origin}/h/{quote(entry['id'])}?v={entry.get('html_version') or 0}"


def _frame_choices(entry: dict) -> list[str] | None:
    """The options a click in the frame may pick, when the question lets it pick any."""
    return [opt["id"] for opt in (entry.get("control") or {}).get("options") or []] if bridged(entry) else None


def _openable_images(entry_id: str, items: list[dict], frame_origin: str) -> dict[str, dict]:
    """The images the frame may ask the page to open: the page builds each address, never the frame."""
    return {
        item["name"]: {"url": _media_href(entry_id, item, frame_origin), "size": int(item.get("size") or 0)}
        for item in items if item.get("kind") == "image"
    }


def _frame_images(entry_id: str, items: list[dict], frame_origin: str) -> str:
    images = _openable_images(entry_id, items, frame_origin)
    return f' data-images="{_esc(json.dumps(images))}"' if images else ""


def _framed_links(entry_id: str, framed: list[dict], frame_origin: str) -> list[dict]:
    """The files the frame shows, to open one by one when the frame does not load."""
    return [
        {"name": item["name"], "url": _media_href(entry_id, item, frame_origin)}
        for item in framed if item.get("kind") != "text"
    ]


def _frame_fail(entry_id: str, items: list[dict], src: str, frame_origin: str) -> str:
    """One line, hidden until the frame stays silent: the picture did not load, and its files as links."""
    links = [
        f'<a href="{_esc(file["url"])}" target="_blank" rel="noopener">{_esc(file["name"])}</a>'
        for file in _framed_links(entry_id, items, frame_origin)
    ]
    files = f" Its files: {', '.join(links)}." if links else ""
    return (
        '<p class="frame-fail" role="status" hidden>The picture did not load. '
        f'<a href="{_esc(src)}" target="_blank" rel="noopener">Open it in a new tab</a>.{files}</p>'
    )


def _file_places(entry: dict) -> tuple[bool, list[dict], list[dict]]:
    """Whether the entry has a frame, the files the frame shows, and the files nothing on the page places."""
    items = entry.get("artifacts") or []
    page_html = store.current_html(entry)
    loose = artifacts.unplaced(entry, items, page_html)
    if page_html:
        placed = artifacts.in_html(page_html)
        return True, [item for item in items if item["name"] in placed], loose
    # With no page of its own, the frame shows the hosted players.
    framed = [item for item in loose if item.get("kind") == "embed"]
    return bool(framed), framed, [item for item in loose if item.get("kind") != "embed"]


def _figure(
    entry: dict, items: list[dict], framed: list[dict], origin: str, page_host: str | None, can_answer: bool,
) -> str:
    """The entry's html page (or its hosted players) in the sandboxed frame, with a line that says how the
    answer below relates to it while there is one to give. framed is the files it shows, linked if it fails."""
    src = _frame_src(entry, origin)
    choices, note = "", "Answer below."
    ids = _frame_choices(entry)
    if ids is not None:
        choices = f' data-choices="{_esc(json.dumps(ids))}"'
        note = "Click a choice in the picture to pick it below. Nothing is sent until you send the answer."
    return (
        f'<div class="frame"><iframe sandbox="{_frame_sandbox(origin, page_host)}" scrolling="no" src="{_esc(src)}"{choices}'
        f'{_frame_images(entry["id"], items, origin)} title="Agent attachment"></iframe>'
        f'{_frame_fail(entry["id"], framed, src, origin)}{f"<p>{_esc(note)}</p>" if can_answer else ""}</div>'
    )


def _env_origins(name: str) -> list[str]:
    raw = os.environ.get(name, "")
    return [p.strip().rstrip("/") for p in raw.split(",") if p.strip()]


_LOCAL_HOSTS = ("127.0.0.1", "localhost")
# The inbox's names from local-sites' Caddy: the Tailnet name and its loopback twin.
_PRETTY_UI_ORIGINS = ("http://inbox.home", "https://inbox.home", "http://inbox.localhost", "https://inbox.localhost")


def _frame_origin(host_header: str | None = None) -> str:
    host = (host_header or "").split(":")[0].lower()
    # Pretty Tailnet names via local-sites / dnsmasq (inbox.home → frame.home).
    if host == "inbox.home" or host.endswith(".home"):
        return os.environ.get("INBOX_FRAME_HOME_ORIGIN", "https://frame.home").rstrip("/")
    # Their loopback twins via local-sites' Caddy (inbox.localhost → inbox-frame.localhost). The Claude
    # browser pane blocks every request a page on a private-network address makes, *.home and the
    # tailnet host included, and lets loopback names through.
    if host.endswith(".localhost"):
        return os.environ.get("INBOX_FRAME_LOCALHOST_ORIGIN", "https://inbox-frame.localhost").rstrip("/")
    configured = _env_origins("INBOX_FRAME_ORIGIN")
    if host in _LOCAL_HOSTS:
        # A page opened on this machine gets its frame from this machine. Claude's browser pane
        # blocks every request a page on the tailnet host makes, so a tailnet frame drew there
        # with none of its pictures.
        local = [o for o in configured if urlparse(o).hostname in _LOCAL_HOSTS]
        return local[0] if local else f"http://127.0.0.1:{os.environ.get('INBOX_FRAME_PORT', FRAME_PORT)}"
    if configured:
        return configured[0]
    if host.endswith(".ts.net"):
        https_port = os.environ.get("INBOX_FRAME_HTTPS_PORT", "8445")
        return f"https://{host}:{https_port}"
    return FRAME_ORIGIN


def _host_ports(origin: str) -> set[tuple[str, int]]:
    """Where an origin or a Host header points, as (host, port). A Host header without a port could be
    either default port, so it names both."""
    parsed = urlparse(origin if "//" in origin else f"//{origin}")
    port = parsed.port or {"http": 80, "https": 443}.get(parsed.scheme)
    return {((parsed.hostname or "").lower(), p) for p in ([port] if port else [80, 443])}


def _frame_sandbox(frame_origin: str, page_host: str | None = None) -> str:
    """The agent frame's sandbox flags. It runs with its own origin (allow-same-origin), because
    Claude's browser pane blocks every request a frame with no origin makes, its own document
    included, and the frame stays blank there. That origin is never the page's: with scripts allowed,
    a frame on the page's own origin could lift its sandbox and act as the inbox. So a frame origin
    that is one of the page's own (configured, default, or this request's host) keeps no origin."""
    port = int(os.environ.get("INBOX_HTTP_PORT", str(HTTP_PORT)))
    page = {
        *_env_origins("INBOX_UI_ORIGIN"),
        f"http://127.0.0.1:{port}", f"http://localhost:{port}", *_PRETTY_UI_ORIGINS,
        *([page_host] if page_host else []),
    }
    own = set().union(*(_host_ports(o) for o in page))
    if _host_ports(frame_origin) & own:
        return "allow-scripts allow-popups"
    return "allow-scripts allow-popups allow-same-origin"


def _authorized(handler: BaseHTTPRequestHandler) -> bool:
    """Direct localhost has no Tailscale header. The port is bound to 127.0.0.1,
    and Tailscale Serve adds the header on every proxied request."""
    if os.environ.get("INBOX_ALLOW_INSECURE") == "1":
        return True
    login = handler.headers.get("Tailscale-User-Login")
    if not login:
        return True
    return login.startswith("tjdsneto@")


def _allowed_origins(handler: BaseHTTPRequestHandler) -> set[str]:
    port = handler.server.server_address[1]
    origins = {
        f"http://127.0.0.1:{port}",
        f"http://localhost:{port}",
        *_PRETTY_UI_ORIGINS,
    }
    origins.update(_env_origins("INBOX_UI_ORIGIN"))
    return origins


def _same_site(handler: BaseHTTPRequestHandler) -> bool:
    """Refuse what a foreign page can make the browser send: a cross-site form post
    (including one from the sandboxed agent frame, whose origin is "null") and a
    DNS-rebound Host. Non-browser callers send neither Origin nor Sec-Fetch-Site."""
    origins = _allowed_origins(handler)
    host = (handler.headers.get("Host") or "").rsplit(":", 1)[0]
    if host and host not in {urlparse(o).hostname for o in origins}:
        return False
    if handler.command != "POST":
        return True
    site = handler.headers.get("Sec-Fetch-Site")
    if site and site != "same-origin":
        return False
    origin = handler.headers.get("Origin")
    return origin is None or origin in origins


def _query_value(qs: dict, key: str) -> str | None:
    values = qs.get(key)
    if not values or values[0] == "":
        return None
    return values[0]


def _dismissed(row: dict) -> bool:
    flag = (row.get("delivery") or {}).get("dismissed")
    return flag is True or flag == "true"


def _cookie(header: str | None, name: str) -> str | None:
    """One cookie's value, by hand: http.cookies gives up on every cookie after one that holds a space or JSON."""
    for part in (header or "").split(";"):
        key, _, value = part.strip().partition("=")
        if key == name:
            return value
    return None


def _choice(qs: dict, cookie_header: str | None, key: str, cookie: str, allowed, default: str) -> tuple[str, str | None]:
    """A remembered view option and, when this request picked one, the Set-Cookie that remembers it.

    A cookie rather than the URL, so the choice survives the live reload, the tab links and the phone."""
    asked = _query_value(qs, key)
    if asked in allowed:
        return asked, f"{cookie}={asked}; Path=/; Max-Age={GROUP_MAX_AGE}; SameSite=Lax"
    value = _cookie(cookie_header, cookie)
    return (value if value in allowed else default), None


def _group_choice(qs: dict, cookie_header: str | None) -> tuple[str, str | None]:
    """The Group by mode."""
    return _choice(qs, cookie_header, "group", GROUP_COOKIE, grouping.GROUPS, "none")


def _sort_choice(qs: dict, cookie_header: str | None) -> tuple[str, str | None]:
    """The Sort by order."""
    return _choice(qs, cookie_header, "sort", SORT_COOKIE, SORTS, "needs")


def _view(qs: dict) -> dict[str, str]:
    """The filters and toolbar choices a link keeps from a query string (parse_qs form), one value each."""
    out: dict[str, str] = {}
    for key in LINK_KEYS:
        value = _query_value(qs, key)
        if not value:
            continue
        if key == "group" and value not in grouping.GROUPS:
            continue
        if key == "sort" and value not in SORTS:
            continue
        out[key] = value
    return out


def _travel_query(qs: dict) -> dict[str, str]:
    """Toolbar sort and group choices that travel in URLs across tab switches and filter clears."""
    view = _view(qs)
    return {key: view[key] for key in ("group", "sort") if key in view}


def _vq(qs: dict) -> str:
    """The view as a query string to append to a link: "?kind=post", or "" for the plain feed."""
    view = _view(qs)
    return f"?{urlencode(view)}" if view else ""


def _project_choice(qs: dict, cookie_header: str | None, projects: list[str] = ()) -> tuple[str | None, str | None]:
    """The project the bar's picker scopes every view to, None for all of them, and, when this request
    picked one, the Set-Cookie that remembers it. A remembered project with no entry left is all of them."""
    asked = _query_value(qs, "project")
    if asked == ALL_PROJECTS:
        return None, f"{PROJECT_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax"
    if asked:
        asked = store.picker_key(asked) or asked
        # Quoted: a path may hold a space or a semicolon, which would end the cookie.
        return asked, f"{PROJECT_COOKIE}={quote(asked, safe='')}; Path=/; Max-Age={GROUP_MAX_AGE}; SameSite=Lax"
    value = unquote(_cookie(cookie_header, PROJECT_COOKIE) or "")
    value = store.picker_key(value) or value
    return (value if value in projects else None), None


def _scoped(qs: dict, project: str | None) -> dict:
    """qs (parse_qs form) narrowed to the picker's project, in place of any project it named."""
    view = {key: values for key, values in qs.items() if key != "project"}
    if project:
        view["project"] = [project]
    return view


def _finished_choice(qs: dict, cookie_header: str | None) -> tuple[bool, str | None]:
    """Whether the Topics page shows finished intents and, when this request set it, the Set-Cookie that remembers it."""
    asked = _query_value(qs, "finished")
    if asked in ("0", "1"):
        return asked == "1", f"{FINISHED_COOKIE}={asked}; Path=/; Max-Age={GROUP_MAX_AGE}; SameSite=Lax"
    return _cookie(cookie_header, FINISHED_COOKIE) == "1", None


def _seen_choice(cookie_header: str | None) -> tuple[datetime | None, str]:
    """The visitor's last-seen timestamp from ib_seen, and the Set-Cookie recording this visit."""
    raw = _cookie(cookie_header, SEEN_COOKIE)
    since: datetime | None = None
    if raw:
        try:
            parsed = datetime.fromisoformat(raw)
            since = parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            since = None
    now = datetime.now(timezone.utc)
    cookie = f"{SEEN_COOKIE}={now.strftime('%Y-%m-%dT%H:%M:%S.%fZ')}; Path=/; Max-Age={GROUP_MAX_AGE}; SameSite=Lax"
    return since, cookie


def _feed_spec(qs: dict, sort: str = "needs") -> dict:
    """Translate query-string view filters and sort choice into store.list_entries arguments."""
    if sort not in SORTS:
        sort = "needs"
    kind = _query_value(qs, "kind")
    engine = _query_value(qs, "engine")
    state = _query_value(qs, "state")
    project = _query_value(qs, "project")
    intent = _query_value(qs, "intent")
    history = _query_value(qs, "history") == "1"
    if history:
        states = [state] if state else list(HISTORY_STATES)
        exclude_dismissed = False
        order = "newest" if sort == "needs" else sort
    else:
        exclude_dismissed = True
        if state:
            states = [] if state in HIDDEN_STATES else [state]
        else:
            states = list(ACTIVE_STATES)
            if not kind:
                kind = "ask"
        order = sort
    base = {
        "kind": kind,
        "states": states,
        "project": project,
        "engine": engine,
        "exclude_dismissed": exclude_dismissed,
        "exclude_activity": True,
    }
    return {
        "base": base,
        "where": {**base, "intent": intent},
        "order": order,
    }


def load_feed(
    conn, qs: dict, sort: str = "needs", *, limit: int | None = None, after: str | dict | None = None,
) -> list[dict]:
    """The rows of a view. sort "needs" is the feed's own order; any other names store.ORDERS."""
    spec = _feed_spec(qs, sort)
    return store.list_entries(conn, **spec["where"], order=spec["order"], limit=limit, after=after)


def load_feed_page(
    conn, qs: dict, sort: str = "needs", *, after: str | dict | None = None, limit: int | None = None,
) -> tuple[list[dict], str | None]:
    """One page of the feed and, when more rows follow, the cursor for Show more."""
    spec = _feed_spec(qs, sort)
    page_limit = max(1, FEED_PAGE_SIZE if limit is None else limit)
    rows = store.list_entries(conn, **spec["where"], order=spec["order"], limit=page_limit + 1, after=after)
    if len(rows) > page_limit:
        page = rows[:page_limit]
        return page, store.encode_cursor(page[-1], spec["order"])
    return rows, None


def load_feed_intents(conn, qs: dict, sort: str = "needs") -> list[tuple[str, str]]:
    """Every intent present in the view before narrowing by intent or paging."""
    spec = _feed_spec(qs, sort)
    return store.list_intents(conn, **spec["base"], order=spec["order"])


def next_entry(listed: list[dict], entry_id: str, after: str | None = None) -> str | None:
    """The entry to open after this one: the one the page was opened with, while it is still listed, else the next row."""
    ids = [row["id"] for row in listed]
    if after and after != entry_id and after in ids:
        return after
    at = ids.index(entry_id) if entry_id in ids else -1
    return ids[at + 1] if at + 1 < len(ids) else None


LOCAL = ZoneInfo("America/Sao_Paulo")
CLOSED_REACH = ("held", "unreachable")
REACH_CHIP = {"held": ("Held", "amber")}
STATE_CHIP = {
    "answered": ("Answered", "blue"), "delivered": ("Answered", "green"), "undelivered": ("Answered, not delivered", "red"),
    "expired": ("Expired", "grey"), "withdrawn": ("Withdrawn", "grey"), "superseded": ("Superseded", "grey"),
    "unread": ("Unread", "blue"), "read": ("Read", "grey"), "archived": ("Archived", "grey"),
}


def _local(value) -> datetime | None:
    if not value:
        return None
    try:
        when = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    except ValueError:
        return None
    # A timestamp with no zone is read as UTC, the registry's own clock; keeping it naive would break any subtraction.
    return when.astimezone(LOCAL) if when.tzinfo else when.replace(tzinfo=timezone.utc).astimezone(LOCAL)


def _clock(value) -> str:
    """09:38 today, "Nov 23" before today."""
    when = _local(value)
    if when is None:
        return ""
    if when.date() == datetime.now(LOCAL).date():
        return when.strftime("%H:%M")
    return f"{when.strftime('%b')} {when.day}"


def _hour(value) -> str:
    when = _local(value)
    return when.strftime("%H:%M") if when else ""


def _day(value) -> str:
    """Today, Yesterday, "Mon, Nov 23", and the year once it is not this one."""
    when = _local(value)
    if when is None:
        return "Undated"
    today = datetime.now(LOCAL).date()
    gap = (today - when.date()).days
    if gap == 0:
        return "Today"
    if gap == 1:
        return "Yesterday"
    label = f"{when.strftime('%a')}, {when.strftime('%b')} {when.day}"
    return label if when.year == today.year else f"{label}, {when.year}"


def _days(rows: list[dict]) -> list[tuple[str, list[dict]]]:
    """The rows under each day's label, in the order they came."""
    groups: list[tuple[str, list[dict]]] = []
    for row in rows:
        label = _day(row.get("created_at"))
        if not groups or groups[-1][0] != label:
            groups.append((label, []))
        groups[-1][1].append(row)
    return groups


def _by_day(rows: list[dict], vq: str = "", initials: dict[str, str] | None = None) -> str:
    """History, one list per day under a heading that sticks below the bar."""
    return "".join(
        f'<section class="day"><h2>{_esc(label)}</h2><ul class="list">'
        + "".join(_card(row, by_day=True, vq=vq, initials=initials) for row in items)
        + "</ul></section>"
        for label, items in _days(rows)
    )


def _group_project(group: grouping.Group) -> str:
    """The project a topic or intent heading names beside its title."""
    return _who(group.lead) if group.key else ""


def _grouped(
    groups: list[grouping.Group], vq: str = "", *, show_project: bool = True,
    initials: dict[str, str] | None = None,
) -> str:
    """Group by: one section per group with a one-line heading; tree nests forked intents one level."""
    def rows(items: list[dict]) -> str:
        return ('<ul class="list">' + _cards(items, vq, initials) + "</ul>") if items else ""

    def heading(group: grouping.Group, tag: str) -> str:
        project = _group_project(group) if show_project and tag == "h2" else ""
        text = " · ".join(bit for bit in (group.title, project) if bit)
        return f'<{tag} title="{_esc(text)}">{_esc(text)}</{tag}>'

    return "".join(
        f'<section class="grp">{heading(group, "h2")}{rows(group.rows)}'
        + "".join(f'<section class="grp sub">{heading(sub, "h3")}{rows(sub.rows)}</section>' for sub in group.subs)
        + "</section>"
        for group in groups
    )


def _ago(value) -> str:
    when = _local(value)
    if when is None:
        return ""
    minutes = int((datetime.now(LOCAL) - when).total_seconds() // 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 60 * 24:
        return f"{minutes // 60} h ago"
    return f"{minutes // (60 * 24)} d ago"


def _held_clock(delivery: dict) -> str:
    """When a held session can hear an answer again, or "" when nobody knows."""
    when = delivery.get("reachable_at")
    if not when:
        return ""
    raw = str(when)
    return raw.split("T", 1)[1][:5] if "T" in raw else raw


def _reach(delivery: dict) -> str:
    word = delivery.get("reachability")
    if not word:
        return ""
    label = REACH_CHIP.get(word, (word.capitalize(), ""))[0]
    clock = _held_clock(delivery)
    if word == "held" and clock:
        return f"{label}, answerable at ~{clock}"
    return label


def _delivery_held(row: dict) -> bool:
    results = (row.get("delivery") or {}).get("results") or []
    return bool(results and isinstance(results[-1], dict) and results[-1].get("result") == "held")


def _state_label(row: dict) -> tuple[str, str] | None:
    """The entry's state in words, with its tone. None for an ordinary open question."""
    state = row["state"]
    delivery = row.get("delivery") or {}
    if row["kind"] == "ask" and state == "open":
        # A normal answerable question carries no state chip; only a held one is an exception.
        return (_reach(delivery), "amber") if delivery.get("reachability") == "held" else None
    if row["kind"] == "ask" and state == "undelivered" and _delivery_held(row):
        return "Answered, held", "amber"
    return STATE_CHIP.get(state, (state.capitalize(), "grey"))


def _chip(row: dict) -> str:
    state, said = row["state"], _state_label(row)
    if said is None:
        return ""
    label, tone = said
    if row["kind"] == "ask" and state in DONE_STATES:
        # The answer's own delivery mark: one tick sent, two once the session has it.
        return f'<span class="chip {tone}">{_ticks("delivered" if state == "delivered" else "sent")}{_esc(label)}</span>'
    dot = "<i></i>" if tone in ("green", "amber", "red") else ""
    return f'<span class="chip {tone}">{dot}{_esc(label)}</span>'


def _urgent(row: dict) -> str:
    return '<span class="chip red">Urgent</span>' if row.get("priority") == "urgent" else ""


def _held_until(delivery: dict) -> str:
    clock = _held_clock(delivery)
    return f"Held until ~{clock}" if clock else "Held"


def _trouble(row: dict) -> str | None:
    """What stands between an answer and the session that asked: held, unanswerable or not-delivered."""
    if row["kind"] != "ask":
        return None
    if row["state"] == "open":
        return {"held": "held", "unreachable": "unanswerable"}.get((row.get("delivery") or {}).get("reachability"))
    return "not-delivered" if row["state"] == "undelivered" else None


def _row_chips(row: dict) -> str:
    """A row's chips: only the exceptions (Urgent, Held until …, Not delivered)."""
    chips, trouble = [_urgent(row)], _trouble(row)
    if trouble == "held":
        chips.append(f'<span class="chip amber"><i></i>{_esc(_held_until(row.get("delivery") or {}))}</span>')
    elif trouble == "not-delivered":
        chips.append('<span class="chip red"><i></i>Not delivered</span>')
    return "".join(chips)


def _recommended(row: dict) -> str:
    """The recommended option's label for an open question, or "" when none is marked."""
    if row["kind"] != "ask" or row["state"] != "open":
        return ""
    options = (row.get("control") or {}).get("options") or []
    option = next((opt for opt in options if isinstance(opt, dict) and opt.get("recommended")), None)
    return (option or {}).get("label") or ""


def _suggested(row: dict) -> str:
    label = _recommended(row)
    return f'<span class="sg">Suggested: <span>{_esc(label)}</span></span>' if label else ""


def _mapped_project_name(project: str | None) -> str:
    """The name the picker uses for this stored path: registry name, Other, or folder name."""
    if not project:
        return ""
    key = store.picker_key(project) or project
    return store.picker_label(key)


def _script(asker: dict) -> str | None:
    """The script that asked. The ana commands say `autopilot` whoever runs them, and someone's chat is not it."""
    script = asker.get("script")
    return None if script == "autopilot" and asker.get("attended") else script


def _who(row: dict) -> str:
    asker = row.get("asker") or {}
    project = asker.get("project")
    return _mapped_project_name(project) if project else (_script(asker) or "")


def _mode(asker: dict) -> str | None:
    """How the asker was running. Only what the ana daemon started is the autopilot. None when nothing says."""
    if asker.get("attended"):
        return "attended"
    if asker.get("run") or asker.get("script") == "autopilot":
        return "autopilot"
    return None if asker.get("attended") is None else "unattended"


# The same three drawings as in web/src/icons.
_ORIGIN_ICON = {
    "attended": ("Attended", '<circle cx="8" cy="5" r="2.5"/><path d="M3 14v-1a5 5 0 0 1 10 0v1"/>'),
    "unattended": ("Unattended", '<circle cx="8.5" cy="4.5" r="2.25"/>'
                   '<path d="M3.5 14v-1a5 5 0 0 1 .7-2.6M7.9 8a5 5 0 0 1 5.6 5v1M2 5l9.5 9.5"/>'),
    "autopilot": ("Autopilot", '<rect x="3.5" y="5" width="9" height="8" rx="2.25"/>'
                  '<path d="M8 5V2.25M6.25 8.5v1M9.75 8.5v1M1.25 8.25v2M14.75 8.25v2"/>'),
    None: ("Attendance unknown", '<circle cx="8" cy="8" r="5.5"/><path d="M6 8h4"/>'),
}


def _session_facts(entry: dict) -> dict | None:
    """Who asked: the session as the registry knows it now, or the script or agent when there is none.
    state, url, title, project and last_seen belong to a session, so they are None without one."""
    asker = entry.get("asker") or {}
    sid = reach.origin_session_id(entry)
    session = entry.get("session_origin") or {}
    if not (sid or asker.get("agent") or asker.get("script") or asker.get("engine")):
        return None
    facts = {
        "id": sid, "engine": session.get("agent_type") or asker.get("engine"), "mode": _mode(asker),
        "agent": asker.get("agent"), "item": asker.get("item"), "script": _script(asker),
        "state": None, "url": None, "title": None, "project": None, "last_seen": None,
    }
    if not sid:
        return facts
    state = session.get("state")
    project = session.get("project") or asker.get("agent_project")
    if not project and asker.get("project"):
        project = _mapped_project_name(asker["project"])
    return {
        **facts,
        "state": state if state in ("live", "idle", "ended") else "unknown",
        "url": f"{reach.REGISTRY_BOARD}/session/{quote(sid, safe='')}",
        "title": session.get("title"), "project": project, "last_seen": session.get("last_ping"),
    }


def _session_pill(entry: dict, *, detail: bool = False) -> str:
    session = _session_facts(entry)
    if session is None:
        return ""
    sid = session["id"]
    label, path = _ORIGIN_ICON[session["mode"]]
    icon = (f'<svg role="img" aria-label="{label}" viewBox="0 0 16 16" fill="none" '
            f'stroke="currentColor" stroke-width="1.4" stroke-linecap="round">{path}</svg>')
    identity = " · ".join(str(bit) for bit in (session["agent"], session["item"]) if bit) or session["script"]
    bits = (session["engine"], sid[:8] if sid else None, identity)
    text = "".join(f"<span>{_esc(bit)}</span>" for bit in bits if bit)
    if not sid:
        return f'<span class="origin-pill">{icon}{text}</span>'
    state = session["state"]
    pill = (
        f'<a class="origin-pill" href="{_esc(session["url"])}" '
        f'target="_blank" rel="noopener" title="Open in Agent Registry">{icon}{text}<span class="origin-state" '
        f'data-state="{state}">{state.capitalize()}</span></a>'
    )
    if detail:
        age = _ago(session["last_seen"])
        seen = f"Seen {age}" if age else "Last seen unknown"
        details = " · ".join([*(_esc(bit) for bit in (session["title"], session["project"]) if bit),
                              f'<span class="nw">{_esc(seen)}</span>'])
        pill += f'<p class="origin-detail">{details}</p>'
    return pill


def _with_session_origins(entries: list[dict]) -> list[dict]:
    sessions = reach.session_origins(entries)
    return [dict(entry, session_origin=sessions.get(reach.origin_session_id(entry))) for entry in entries]


_KIND_BADGE = {
    "ask": ("q", "Question", '<path d="M4.3 4.5a1.75 1.75 0 1 1 2.5 1.6c-.5.3-.8.7-.8 1.2v.2" fill="none" stroke="currentColor" '
            'stroke-width="1.6" stroke-linecap="round"/><circle cx="6" cy="9.6" r=".9" fill="currentColor"/>'),
    "post": ("r", "Report", '<circle cx="6" cy="3.4" r=".95" fill="currentColor"/><path d="M6 5.6v3.6" fill="none" '
             'stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'),
}


def _avatar_name(row: dict) -> str:
	"""The display name a row's avatar stands for: the question's source project, else the asker's
	project, script or engine, else "?"."""
	source = row.get("source") or {}
	if row.get("kind") == "ask" and source.get("project"):
		project = source["project"]
		return Path(project).name or project
	return _who(row) or (row.get("asker") or {}).get("engine") or "?"


def _avatar_project_path(row: dict) -> str | None:
	"""Absolute or bare project path used to look the row up in the project registry."""
	source = row.get("source") or {}
	if row.get("kind") == "ask" and source.get("project"):
		return str(source["project"])
	asker = row.get("asker") or {}
	project = asker.get("project")
	return str(project) if project else None


def _registry_icon(row: dict) -> tuple[str | None, str | None]:
	"""Optional (icon, colour) from the agent-tools project registry."""
	path = _avatar_project_path(row) or _avatar_name(row)
	project = store._registry_match(path)
	if not project:
		return None, None
	icon = project.get("icon")
	colour = project.get("colour")
	return (str(icon) if icon else None), (str(colour) if colour else None)


def _icon_is_image(icon: str) -> bool:
	path = Path(icon).expanduser()
	return path.is_file() and path.suffix.casefold() in {
		".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg",
	}


def _icon_data_uri(icon: str) -> str | None:
	"""Embed a small local image as a data URI so the inbox page can show it."""
	import base64
	path = Path(icon).expanduser()
	suffix = path.suffix.casefold()
	mime = {
		".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
		".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
	}.get(suffix)
	if not mime or not path.is_file():
		return None
	try:
		raw = path.read_bytes()
	except OSError:
		return None
	if len(raw) > 256_000:
		return None
	return f"data:{mime};base64,{base64.standard_b64encode(raw).decode('ascii')}"


def _avatar_initials(names: list[str]) -> dict[str, str]:
	"""Avatar display name -> initials: the first letter, or the first two when two distinct names share it."""
	unique = {name for name in names if name}
	counts = Counter(name[:1].casefold() for name in unique)
	return {
		name: (name[:2].capitalize() if counts[name[:1].casefold()] > 1 and len(name) > 1 else name[:1].upper())
		for name in unique
	}


def _initials_for(rows: list[dict], projects: list[str] = ()) -> dict[str, str]:
	"""Initials for every avatar a page renders: the picker's projects and each rendered row's avatar."""
	names = [Path(path).name or path for path in projects]
	names.extend(_avatar_name(row) for row in rows)
	return _avatar_initials(names)


def _avatar_face(row: dict, initials: dict[str, str] | None = None) -> dict:
	"""What an entry's avatar shows: the project's picture or emoji from the registry (with its colour), else
	its initials. initials is always there, for a picture that does not load."""
	name = _avatar_name(row)
	icon, colour = _registry_icon(row)
	image = bool(icon) and _icon_is_image(icon)
	emoji = icon if icon and not image else None
	return {
		"name": name, "initials": (initials or {}).get(name) or name[:1].upper(),
		"picture": _icon_data_uri(icon) if image else None, "emoji": emoji, "colour": colour if emoji else None,
	}


def _avatar(row: dict, small: bool = False, kind: bool = False, initials: dict[str, str] | None = None) -> str:
	"""Project icon from the registry when set; otherwise initials. kind adds a corner badge."""
	face = _avatar_face(row, initials)
	tone = sum(face["name"].encode()) % 7
	size = " sm" if small else ""
	style = ""
	if face["picture"]:
		inner = f'<img src="{face["picture"]}" alt="">'
		classes = f"av{size}"
	elif face["emoji"]:
		inner = _esc(face["emoji"])
		classes = f"av emoji{size}"
		if face["colour"]:
			style = f' style="background:{_esc(face["colour"])}"'
	else:
		inner = _esc(face["initials"])
		classes = f"av av{tone}{size}"
	if not kind or row.get("kind") not in _KIND_BADGE:
		return f'<span class="{classes}"{style} aria-hidden="true">{inner}</span>'
	cls, label, icon = _KIND_BADGE[row["kind"]]
	return (
		f'<span class="{classes}"{style} role="img" aria-label="{label}">{inner}'
		f'<i class="kb {cls}"><svg viewBox="0 0 12 12" aria-hidden="true">{icon}</svg></i></span>'
	)


def _bar(
    left: str,
    since: tuple[int, str] | None = None,
    tools: str = "",
    tabs: str = "",
    picker: str = "",
) -> str:
    """The top bar: left (title or Back) with the project picker, the view pills, and new-since count with tools."""
    right = (
        f'<span class="since" role="status">{since[0]} new<span class="lg"> since {_esc(since[1])}</span></span>'
        if since and since[0] > 0 else ""
    )
    return (
        f'<header class="bar"><div class="bar-in"><div class="lead">{left}{picker}</div>{tabs}'
        f'<div class="tools">{right}{tools}</div></div></header>'
    )


def _project_labels(projects: list[str]) -> dict[str, str]:
    """Each picker key's name: the registry name, Other, or the folder name (parent/name on a clash)."""
    names = [store.picker_label(path) for path in projects]
    folder = {
        path: (f"{Path(path).parent.name}/{name}" if names.count(name) > 1 and path != store.OTHER_PROJECT else name)
        for path, name in zip(projects, names)
    }
    return folder


def _project_picker(qs: dict, projects: list[str], base: str = "/") -> str:
    """The bar's project picker: All projects, registered projects, then unregistered ones.

    It submits to base, the feed or an entry page, and keeps the tab's filters. The server remembers the
    pick and drops it from the address, so every tab and page after it lists that project."""
    project = _query_value(qs, "project")
    if project:
        project = store.picker_key(project) or project
    if project and project not in projects:
        projects = [project, *projects]
    labels = _project_labels(list(projects))
    hidden = "".join(f'<input type="hidden" name="{key}" value="{_esc(value)}">' for key, value in _view(qs).items())
    registered = [path for path in projects if store.picker_group(path) == "registered"]
    unregistered = [path for path in projects if store.picker_group(path) != "registered"]

    def options(paths: list[str]) -> str:
        return "".join(
            f'<option value="{_esc(path)}"{" selected" if path == project else ""}>{_esc(labels[path])}</option>'
            for path in paths
        )

    opts = f'<option value="{ALL_PROJECTS}"{"" if project else " selected"}>All projects</option>'
    if registered:
        opts += f'<optgroup label="Registered">{options(registered)}</optgroup>'
    if unregistered:
        opts += f'<optgroup label="Unregistered">{options(unregistered)}</optgroup>'
    on = " on" if project else ""
    return (
        f'<form class="proj{on}" method="get" action="{_esc(base)}">{hidden}'
        f'<span class="sel"><select name="project" aria-label="Project" title="Project">{opts}</select></span>'
        '<button class="btn go" type="submit">Go</button></form>'
    )


# Shown on entry pages that carry the feed pane. Wide: collapses the column. Narrow: opens a drawer.
_PANE_TOGGLE = (
    '<button type="button" class="pane-toggle" aria-controls="inbox-pane" aria-expanded="true" title="Hide list (L)">'
    '<svg viewBox="0 0 20 20" aria-hidden="true"><path fill="currentColor" d="M3 4h14v2H3zm0 5h14v2H3zm0 5h14v2H3z"/></svg>'
    '<span class="lg">List</span></button>'
)


def _cards(rows: list[dict], vq: str = "", initials: dict[str, str] | None = None) -> str:
    """Feed rows, with open questions on the same blocker folded into one row (grouping.clusters)."""
    return "".join(
        _card(lead, vq=vq, members=members, initials=initials)
        for lead, members in grouping.clusters(rows)
    )


def _blocked_line(members: list[dict], vq: str = "") -> str:
    """Under a clustered row: what each question in it blocks, each a link to that question."""
    links = "".join(
        f'<a href="/e/{_esc(row["id"])}{_esc(vq)}" title="{_esc(row["title"])}">{_esc(grouping.blocked_item(row))}</a>'
        for row in members
    )
    key = grouping.blocker_of(members[0]) or ""
    return f'<p class="blocked" title="{_esc(key)}"><span>Blocks</span>{links}</p>'


def _row_topic(row: dict) -> list[dict]:
    """The topic path a row shows: a report's, or a question's when the asker named it (a script, or --topic)."""
    path = grouping.path_of(row)
    named = path and (path[-1].get("explicit") or (row.get("asker") or {}).get("script"))
    return path if row["kind"] != "ask" or named else []


def _card(
    row: dict, *, pick: bool = True, current: bool = False, by_day: bool = False, vq: str = "",
    members: list[dict] | None = None, initials: dict[str, str] | None = None,
) -> str:
    """One feed row. vq is the view its link keeps, so the entry page lists the same feed.
    members: the open questions on this row's blocker, itself first; more than one makes it a cluster."""
    cluster = members if members and len(members) > 1 else None
    pill = _session_pill(row)
    answer = row.get("answer") or {}
    said = f"You: {_shown(row, answer.get('value'))}" if row["kind"] == "ask" and answer else ""
    # The about line comes from the question's source; a post shows its project and topic path instead.
    source = row.get("source") if row["kind"] == "ask" else None
    project = (row.get("asker") or {}).get("project") if not source else None
    meta = " · ".join(_esc(bit) for bit in (_mapped_project_name(project), said) if bit)
    unread = " unread" if row["kind"] == "post" and row["state"] == "unread" else ""
    path = _row_topic(row)
    ctx = grouping.context(path)
    line = ""
    if source:
        identity = _source_identity(source)
        title = source["title"]
        suffix = f"&nbsp;{_esc(title)}" if title else ""
        line = (
            f'<span class="ctx" title="{_esc(_source_label(source))}">'
            f'<span class="ctx-id">{_esc(identity)}</span>'
            f'<span class="ctx-title">{suffix}</span></span>'
        )
    elif ctx:
        # One span per part, so a narrow row ellipsizes the name in the middle, never the topic.
        names = [grouping.name(node) for node in path]
        more = '<span class="ctx-more">…&nbsp;›&nbsp;</span>' if len(names) > 2 else ""
        lead = f'<span class="ctx-lead">{_esc(names[-2])}</span>' if len(names) > 1 else ""
        last = f'<span class="ctx-last">{"&nbsp;› " if lead else ""}{_esc(names[-1])}</span>'
        line = f'<span class="ctx" title="{_esc(ctx[1])}">{more}{lead}{last}</span>'
    has = " has-ctx" if source or ctx else ""
    suggested = _suggested(row)
    has += " has-sg" if suggested else ""
    if cluster:
        # One box for the whole cluster: /batch splits the comma-joined ids.
        ids, label = ",".join(m["id"] for m in cluster), f"Select the {len(cluster)} questions on this blocker"
    else:
        ids, label = row["id"], f"Select {row['id']}"
    box = (
        f'<label class="pick"><input type="checkbox" name="id" value="{_esc(ids)}" aria-label="{_esc(label)}"></label>'
        if pick else ""
    )
    here = ' aria-current="page"' if current else ""
    blocked = _blocked_line(cluster, vq) if cluster else ""
    count = f'<span class="chip">{len(cluster)} questions</span>' if cluster else ""
    id_buttons = "".join(_copy_id(m["id"]) for m in (cluster or [row]))
    foot = f'<div class="row-foot">{id_buttons}{pill}</div>'
    return (
        f'<li class="item">{box}<div class="row-body has-foot">'
        f'<a class="row{unread}{has}" href="/e/{_esc(row["id"])}{_esc(vq)}"{here}>'
        f'{_avatar(row, kind=True, initials=initials)}<b>{_esc(row["title"])}</b>{line}{suggested}'
        f'<time>{_esc(_hour(row.get("created_at")) if by_day else _clock(row.get("created_at")))}</time>'
        f'<small>{meta}</small>'
        f'<span class="chips">{_row_chips(row)}{count}</span></a>{blocked}{foot}</div>'
        "</li>"
    )


TABS = (
    ("To answer", "/", {}),
    ("Updates", "/?kind=post", {"kind": "post"}),
    ("Runs", "/?activity=1", {"activity": "1"}),
    ("Done", "/?history=1", {"history": "1"}),
)


def _tab(current: dict) -> tuple[str, dict]:
    """The tab a view belongs to."""
    if current.get("activity") == "1":
        pick = 2
    elif current.get("history"):
        pick = 3
    elif current.get("kind") == "post":
        pick = 1
    else:
        pick = 0
    return TABS[pick][1], TABS[pick][2]


def _tab_href(href: str, base: str, carry: dict[str, str] | None = None) -> str:
    """A tab's link from base: the feed, or an entry page, which keeps him on that entry."""
    target = href if base == "/" or href == "/?activity=1" else (base + (f"?{href.partition('?')[2]}" if href.partition("?")[2] else ""))
    if not carry:
        return target
    path, _, query = target.partition("?")
    params = {k: v[0] for k, v in parse_qs(query).items() if v}
    params.update(carry)
    return f"{path}?{urlencode(params)}"


def _tabs(
    home: str, base: str = "/", counts: tuple[int, int] = (0, 0), carry: dict[str, str] | None = None,
) -> str:
    """The view tabs, with the one at home marked current and answerable/unread counts on To answer and Updates."""
    mark = ' aria-current="page"'
    to_answer, updates = counts
    tabs = []
    for label, href, _ in TABS:
        count = to_answer if href == "/" else (updates if href == "/?kind=post" else 0)
        badge = f' <span class="n">{count}</span>' if count else ""
        if href == "/" and count:
            aria = f' aria-label="To answer, {count} question{"" if count == 1 else "s"}"'
        elif href == "/?kind=post" and count:
            aria = f' aria-label="Updates, {count} unread"'
        else:
            aria = ""
        tabs.append(f'<a href="{_esc(_tab_href(href, base, carry))}"{mark if href == home else ""}{aria}>{label}{badge}</a>')
    return f'<nav class="tabs" aria-label="Views">{"".join(tabs)}</nav>'


def _group_select(group: str, *, bare: bool = False) -> str:
    opts = "".join(
        f'<option value="{value}"{" selected" if value == group else ""}>{label}</option>' for value, label in GROUP_LABELS
    )
    if bare:
        return f'<select name="group" aria-label="Group by">{opts}</select>'
    return f'<label>Group by<select name="group">{opts}</select></label>'


def _sort_select(sort: str, *, bare: bool = False) -> str:
    opts = "".join(
        f'<option value="{value}"{" selected" if value == sort else ""}>{label}</option>' for value, label in SORT_LABELS
    )
    if bare:
        return f'<select name="sort" aria-label="Sort by">{opts}</select>'
    return f'<label>Sort by<select name="sort">{opts}</select></label>'


def _nav(
    qs: dict, intents: list[tuple[str, str]] = (), group: str = "none",
    sort: str = "needs", base: str = "/", counts: tuple[int, int] = (0, 0),
) -> tuple[str, str]:
    """The view tabs, and the filter button and panel.

    base is the page they act on: the feed (where filters sit in the list toolbar under the bar),
    or an entry page (where filters sit in the header bar and keep Sort by).
    The project is the bar's picker, not a filter here."""
    current = {key: _query_value(qs, key) for key in ("activity", "kind", "state", "history") if _query_value(qs, key)}
    home, want = _tab(current)
    carry = _travel_query(qs)
    if home == "/?activity=1":
        return _tabs(home, counts=counts, carry=carry), ""
    # The filter panel narrows the current tab: it keeps the tab's history, and counts
    # only what differs from the tab. Group by and Sort by are views, so they are never counted.
    hidden = '<input type="hidden" name="history" value="1">' if current.get("history") else ""
    if base == "/":
        hidden += "".join(f'<input type="hidden" name="{k}" value="{_esc(v)}">' for k, v in carry.items())
    elif "group" in carry:
        hidden += f'<input type="hidden" name="group" value="{_esc(carry["group"])}">'
    on = sum(
        1 for key in ("kind", "engine", "state", "intent")
        if (
            (_query_value(qs, key) or "ask") != "ask"
            if key == "kind" and home == "/" and not current.get("history")
            else (
                _query_value(qs, key) not in (None, "open")
                if key == "state" and home == "/" and not current.get("history") and _query_value(qs, "kind") in (None, "ask")
                else _query_value(qs, key) != want.get(key)
            )
        )
    )
    intent = _query_value(qs, "intent")
    if intent and intent not in {value for value, _ in intents}:
        intents = [(intent, intent), *intents]

    def options(label: str, key: str, names) -> str:
        """names are values, or (value, label) pairs."""
        chosen = _query_value(qs, key)
        pairs = [name if isinstance(name, tuple) else (name, name) for name in names]
        opts = "".join(
            f'<option value="{_esc(value)}"{" selected" if value == chosen else ""}>{_esc(text)}</option>' for value, text in pairs
        )
        return f'<label>{label}<select name="{key}"><option value="">Any {label.lower()}</option>{opts}</select></label>'

    badge = f"<b>{on}</b>" if on else ""
    said = f", {on} on" if on else ""
    clear = f'<a class="btn" href="{_esc(_tab_href(home, base, carry))}">Clear</a>' if on else ""
    btn_label = '<span class="lg">Filters</span>' if base == "/" else ""
    filters = (
        f'<details class="filt{" on" if on else ""}"><summary aria-label="Filters{said}" title="Filters">{_FUNNEL}{btn_label}{badge}</summary>'
        f'<form method="get" action="{_esc(base)}">'
        + hidden
        + options("Type", "kind", (("ask", "Question"), ("post", "Report")))
        + options("Engine", "engine", ("claude", "codex", "cursor"))
        + options("State", "state", ("open", "unread", "answered", "delivered", "undelivered", "expired", "read"))
        + (options("Intent", "intent", intents) if intents else "")
        + (_sort_select(sort) if base != "/" else "")
        + f'<div class="pair">{clear}<button class="btn go" type="submit">Apply</button></div>'
        "</form></details>"
    )
    return _tabs(home, base, counts, carry), filters


def _toolbar(qs: dict, group: str, sort: str, filters: str) -> str:
    """The list toolbar under the bar: sort, group, and the filters popover."""
    view = _view(qs)
    hidden = "".join(
        f'<input type="hidden" name="{key}" value="{_esc(value)}">'
        for key, value in view.items() if key not in ("sort", "group")
    )
    return (
        '<div class="toolbar" role="region" aria-label="List controls">'
        '<form class="tb-form" method="get" action="/">'
        + hidden
        + f'<label class="tb-ctl"><span class="tb-lbl">Sort</span>{_sort_select(sort, bare=True)}</label>'
        + f'<label class="tb-ctl"><span class="tb-lbl">Group</span>{_group_select(group, bare=True)}</label>'
        + '<button class="btn go" type="submit">Apply</button>'
        "</form>"
        + filters
        + "</div>"
    )


def _run_days(rows: list[dict], projects: list[str]) -> list[tuple[str, list[tuple[str, list[dict]]]]]:
    """The runs under each day's label, and in a day under each project's name."""
    days = {}
    for row in rows:
        when = _local(row["created_at"])
        groups = days.setdefault(when.date(), {})
        groups.setdefault(store.picker_key(row["project"]) or row["project"], []).append(row)
    labels = _project_labels(projects)

    def name(project: str | None) -> str:
        return labels.get(store.picker_key(project) or project, labels.get(project, "Unknown project"))

    return [
        (_day(next(iter(groups.values()))[0]["created_at"]), [(name(project), runs) for project, runs in groups.items()])
        for groups in days.values()
    ]


def _activity_page(rows: list[dict], qs: dict, counts: tuple[int, int], projects: list[str]) -> str:
    sections = []
    for day, groups in _run_days(rows, projects):
        sections.append(f'<section class="day"><h2>{_esc(day)}</h2>')
        for label, runs in groups:
            failed = sum(run["failed"] for run in runs)
            count = f'{len(runs)} {"run" if len(runs) == 1 else "runs"} · {failed} failed'
            links = "".join(
                f'<li><a href="/e/{_esc(run["id"])}?activity=1">{_esc(run["title"])}</a></li>'
                for run in runs
            )
            sections.append(
                f'<details class="activity-group"><summary><b>{_esc(label)}</b> '
                f'<span>· {count}</span></summary><ul>{links}</ul></details>'
            )
        sections.append("</section>")
    body = "".join(sections) or '<p class="empty"><b>No activity yet</b>Autopilot run notices will show up here.</p>'
    tabs = _tabs("/?activity=1", counts=counts, carry=_travel_query(qs))
    return (
        _HEAD.format(title="Inbox Activity", body="")
        + _bar("<h1>Inbox</h1>", tabs=tabs, picker=_project_picker(qs, projects))
        + "<main>" + body + "</main>" + _SCRIPT
    )


def _feed_page(
    rows: list[dict], qs: dict, error: str | None = None, banner: str = "",
    counts: tuple[int, int] = (0, 0), since: tuple[int, str] | None = None,
    projects: list[str] = (), intents: list[tuple[str, str]] = (), group: str = "none", sort: str = "needs",
    next_cursor: str | None = None,
) -> str:
    err = f'<p class="notice err" role="alert">{_esc(error)}</p>' if error else ""
    vq = _vq(qs)
    line = f'<p class="notice warn">{_esc(banner)}</p>' if banner else ""
    if rows:
        rows = _with_session_origins(rows)
        initials = _initials_for(rows, projects)
        if group != "none":
            listing = _grouped(grouping.group_rows(rows, group), vq, show_project=(group != "project"), initials=initials)
        elif _query_value(qs, "history") == "1":
            listing = _by_day(rows, vq, initials)
        else:
            listing = '<ul class="list">' + _cards(rows, vq, initials) + "</ul>"
        more = ""
        if next_cursor:
            params = {**_view(qs), "after": next_cursor}
            more = f'<p class="more"><a class="btn" href="/?{_esc(urlencode(params))}">Show more</a></p>'
        body = (
            f'<form method="post" action="/batch{_esc(vq)}">'
            + listing
            + '<div class="actions">'
            '<button class="btn danger" type="submit" name="action" value="withdraw">Withdraw</button>'
            '<button class="btn" type="submit" name="action" value="dismiss">Dismiss</button>'
            "</div></form>"
            + more
        )
    else:
        # The picked project is the inbox he is looking at, not a filter: an empty one is caught up.
        if any(key not in ("group", "sort", "project") for key in qs):
            body = '<p class="empty"><b>Nothing here</b>Nothing matches this view.</p>'
        else:
            body = (
                '<p class="empty"><b>All caught up</b>New questions land here. '
                'Answered questions and read reports are in <a href="/?history=1">Done</a>.</p>'
            )
    tabs, filters = _nav(qs, intents, group, sort, counts=counts)
    toolbar = _toolbar(qs, group, sort, filters)
    return (
        _HEAD.format(title="Inbox", body="")
        + _bar("<h1>Inbox</h1>", since, "", tabs, _project_picker(qs, projects))
        + "<main>"
        + toolbar
        + line
        + err
        + body
        + "</main>"
        + _SCRIPT
    )


def clarify_text(kind: str, entry_id: str) -> str:
    """What More info and Simplify send to the session. The same words land in the thread."""
    command = (
        f"Run `agt inbox update {entry_id}` with JSON on stdin "
        '(any of "summary", "digest", "links", "context", "detail", "html", "title"; omit a field to leave it). '
        "Do not point me at a file, and do not open a second question."
    )
    if kind == "more":
        return (
            f"I can't answer {entry_id} from the page. Update this entry with the missing material, "
            f"the text the decision turns on, in detail. {command}"
        )
    if kind == "simpler":
        return (
            f"Rewrite {entry_id} so I can answer it in one read. Keep every fact the decision turns on. {command}"
        )
    raise ValidationError("clarify must be more or simpler")


def _options(control: dict) -> list[dict]:
    """The recommended option leads, its description the reason; the rest keep the asker's order."""
    return sorted(control.get("options") or [], key=lambda opt: not opt.get("recommended"))


def _offers_other(control: dict) -> bool:
    """A choice ends with Other, unless the asker already has an option by that id."""
    return control.get("type") == "choice" and not any(opt.get("id") == "other" for opt in control.get("options") or [])


def _revise_label(change: bool) -> str:
    """change: the question approves a change under review, so revising is asking for changes."""
    return "Request changes" if change else "Revise"


def _control_fields(control: dict) -> str:
    ctype = control.get("type")
    if ctype in ("choice", "multi"):
        kind = "radio" if ctype == "choice" else "checkbox"
        fields = []
        for opt in _options(control):
            rec = "<em>Recommended</em>" if opt.get("recommended") else ""
            checked = " checked" if opt.get("default") else ""
            desc = f"<small>{_esc(opt['description'])}</small>" if opt.get("description") else ""
            fields.append(
                f'<label class="opt"><input type="{kind}" name="value" value="{_esc(opt["id"])}"{checked}>'
                f'<span>{_esc(opt["label"])}{desc}</span>{rec}</label>'
            )
        if _offers_other(control):
            fields.append(
                '<label class="opt"><input type="radio" name="value" value="other">'
                "<span>Other<small>None of these. The comment is the reply.</small></span></label>"
            )
        return "".join(fields)
    if ctype == "text":
        if control.get("size") == "long":
            return '<textarea class="field" name="value" placeholder="Type your answer" aria-label="Your answer"></textarea>'
        return '<input class="field" name="value" placeholder="Type your answer" aria-label="Your answer">'
    return ""


def _control_buttons(control: dict, *, change: bool = False) -> str:
    if control.get("type") == "approve":
        return (
            '<div class="pair send"><button class="btn primary" type="submit" name="value" value="approve">Approve</button>'
            f'<button class="btn" type="submit" name="value" value="revise">{_revise_label(change)}</button></div>'
        )
    return '<div class="send"><button class="btn primary" type="submit">Send answer</button></div>' if control.get("type") else ""


def _comment_field(hint: str, label: str = "Comment") -> str:
    """Several lines, growing with the text (0191 R-9)."""
    return f'<textarea class="field comment" name="comment" rows="1" placeholder="{hint}" aria-label="{label}"></textarea>'


def _closed_notice(delivery: dict) -> str:
    word = delivery.get("reachability")
    if word == "held":
        when = _reach(delivery).partition("answerable at ")[2]
        later = f" at {when}" if when else " later"
        return f'<p class="notice warn">This session is out of tokens. You can answer{_esc(later)}.</p>'
    return ""


def _get_command(entry_id: str) -> str:
    """What a session that held an answer runs to read it."""
    return f"agt inbox get {entry_id}"


def _held_delivery_notice(entry_id: str, *, followup: bool = False) -> str:
    what = "the last follow-up" if followup else "this answer"
    end = "" if followup else ", then dismiss this entry"
    return (
        f'<p class="notice warn">The session held {what} (often because its permission mode differs), '
        "so no more nudges will be sent. Give it in that session's chat "
        f"(or tell the session to run <code>{_esc(_get_command(entry_id))}</code>){end}.</p>"
    )


def _dismissable(entry: dict) -> bool:
    """Anything still in the feed can be dismissed: not archived, withdrawn, superseded, or already dismissed."""
    return entry["state"] not in HIDDEN_STATES and not _dismissed(entry)


# Dismissing a live open question withdraws it and ends the agent's wait, so the click and E both ask first.
WITHDRAW_CONFIRM = "Withdraw this question? The agent stops waiting for an answer."


_DOTS = (
    '<svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">'
    '<circle cx="4.5" cy="10" r="1.6"/><circle cx="10" cy="10" r="1.6"/><circle cx="15.5" cy="10" r="1.6"/></svg>'
)


def _more_menu(*items: str) -> str:
    """The bar's "…" menu, on a page that has something to put in it."""
    inner = "".join(items)
    if not inner:
        return ""
    return (
        f'<details class="more-menu"><summary aria-label="More actions" title="More actions">{_DOTS}</summary>'
        f'<div class="menu">{inner}</div></details>'
    )


def _drop_form(entry: dict, then: str) -> str:
    """The Dismiss item in the bar's "…" menu, for every entry that has no full-width one. E presses it, closed or open."""
    ask = ' data-confirm="' + _esc(WITHDRAW_CONFIRM) + '"' if entry["kind"] == "ask" and entry["state"] == "open" else ""
    return (
        f'<form class="drop" method="post" action="/e/{_esc(entry["id"])}/dismiss{then}">'
        f'<button class="btn" type="submit" data-dismiss{ask} title="Dismiss (E)">Dismiss</button></form>'
    )


_OPEN_ICON = (
    '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 4H4.5v11.5H16V12"/>'
    '<path d="M11 3.5h5.5V9M16.5 3.5 9 11"/></svg>'
)


def _link_button(url: str, label: str, note: str | None = None) -> str:
    return (
        f'<a href="{_esc(url)}" target="_blank" rel="noopener"><span><b>{_esc(label)}</b>{_OPEN_ICON}</span>'
        + (f"<small>{_esc(note)}</small>" if note else "")
        + "</a>"
    )


def _link_facts(entry: dict) -> tuple[str, list[dict]]:
    """The entry's source as a plain line when it has no address, and every page to open: the source first."""
    line, links, url = "", [], ""
    source = entry.get("source")
    if source:
        identity, title, url = _source_identity(source), source.get("title") or "", _source_url(source)
        if url:
            links.append({"url": url, "label": identity or title or "Open source", "note": title if identity else None})
        elif identity or title:
            line = _source_label(source)
    # A link to the item the source button already opens would say it twice.
    links += [
        {"url": link["url"], "label": link["label"], "note": link.get("note")}
        for link in entry.get("links") or [] if not url or link["url"] != url
    ]
    return line, links


def _links(entry: dict) -> str:
    """Right under the title: the item the entry is about, then the pages to open, as large buttons.
    Never folded (0181 R-12). A source with no address is a plain line in the same place."""
    said, links = _link_facts(entry)
    line = f'<p class="source-line">{_esc(said)}</p>' if said else ""
    buttons = [_link_button(link["url"], link["label"], link["note"]) for link in links]
    row = f'<nav class="links" aria-label="Links to open">{"".join(buttons)}</nav>' if buttons else ""
    return line + row


_THUMB = (
    '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true"{turn}><path d="M6.2 8.6v8H3.4v-8zM6.2 8.6l3.3-5.8c1.2 0 2 .9 2 2.1v2.9h4a1.5 1.5 0 '
    '0 1 1.5 1.8l-1.1 5.7a1.6 1.6 0 0 1-1.6 1.3H6.2"/></svg>'
)


def _summary(entry: dict, rendered: str) -> str:
    """The summary, with the thumbs that rate it (0191 R-10). The mark says which text the page shows."""
    if not rendered:
        return ""
    now = entry.get("summary_rating")
    buttons = "".join(
        f'<button type="button" value="{value}" aria-pressed="{"true" if value == now else "false"}" '
        f'aria-label="{label}" title="{label}">{_THUMB.format(turn=turn)}</button>'
        for value, label, turn in (("up", "Good summary", ""), ("down", "Bad summary", ' style="transform: rotate(180deg)"'))
    )
    return (
        f'<div class="md sum">{rendered}<div class="rate" role="group" aria-label="Rate this summary" '
        f'data-action="/e/{_esc(quote(entry["id"]))}/rating" data-mark="{store.summary_mark(entry["summary"])}">{buttons}</div></div>'
        '<p class="rate-fail" role="alert" hidden></p>'
    )


def _fold_label(post: bool, detail: str) -> str:
    return "Full report" if post and detail else "Remember the context"


def _fold(context: str, detail: str, *, post: bool) -> str:
    """The page's only fold: the background (context, then detail), closed at every width (0191 R-1, R-2).
    On a question it comes above the answer, which never depends on it. On a post the detail is the
    report itself, so the fold is named for it and comes last (0205)."""
    inner = "".join(f'<div class="md">{layer}</div>' for layer in (context, detail) if layer)
    return f'<details class="entry-fold"><summary>{_fold_label(post, detail)}</summary>{inner}</details>' if inner else ""


def _dismiss_form(entry_id: str, then: str) -> str:
    """Clear this entry from the queue: withdraw when open and unreachable, hide when undelivered."""
    return (
        f'<form class="dismiss" method="post" action="/e/{_esc(entry_id)}/dismiss{then}">'
        '<button class="btn" type="submit" data-dismiss title="Dismiss (E)">Dismiss</button></form>'
    )


def _answer_words(entry: dict, value) -> list[str]:
    """What was answered in the words of the options, one for each value."""
    labels = {opt["id"]: opt["label"] for opt in (entry.get("control") or {}).get("options") or []}
    if "other" not in labels:
        labels["other"] = "Other"
    values = value if isinstance(value, list) else [value]
    return [labels.get(item, str(item)) for item in values]


def _shown(entry: dict, value) -> str:
    return ", ".join(_answer_words(entry, value))


VIA = {"telegram": "Telegram", "web": "the web", "cli": "the CLI", "chat": "the chat", "say": "voice"}


def _ticks(state: str) -> str:
    """Telegram's marks: one tick when sent, two once the session has it.

    The second tick is its own path, so the page can draw it in when delivery lands.
    """
    second = '<path class="t2" d="M7.5 11 8.5 12 15 4.5"/>' if state == "delivered" else ""
    label = "Delivered" if state == "delivered" else "Sent"
    return (
        f'<svg class="ticks" viewBox="0 0 17 16" fill="none" stroke="currentColor" stroke-width="1.8" '
        f'stroke-linecap="round" stroke-linejoin="round" role="img" aria-label="{label}">'
        f'<path d="M1.5 8.5 5 12 11.5 4.5"/>{second}</svg>'
    )


def _answer_delivery(entry: dict) -> dict:
    """Where the answer is on its way to whoever asked: held or failed (it did not land), delivered
    (resumed: the session came back to read it), saved (no session to send it to) or sent (now: it is
    being delivered at this moment)."""
    delivery = entry.get("delivery") or {}
    if entry["state"] == "undelivered":
        return {"is": "held" if _delivery_held(entry) else "failed"}
    if entry["state"] == "delivered":
        return {"is": "delivered", "resumed": bool(delivery.get("headless"))}
    if not (entry.get("asker") or {}).get("session_id"):
        return {"is": "saved", "for": _who(entry) or "the asker"}
    return {"is": "sent", "now": bool(delivery.get("inflight"))}


def _answered(entry: dict) -> str:
    answer = entry.get("answer")
    if not answer:
        return ""
    where = _answer_delivery(entry)
    if where["is"] == "held":
        mark, state = '<span class="chip amber"><i></i>Not delivered: held by the session</span>', "failed"
    elif where["is"] == "failed":
        mark, state = '<span class="chip red"><i></i>Not delivered: the session never picked it up</span>', "failed"
    elif where["is"] == "delivered":
        words = "Delivered" + (", the session resumed to read it" if where["resumed"] else " to the session")
        mark, state = f'<span class="sent delivered">{_ticks("delivered")}{_esc(words)}</span>', "delivered"
    elif where["is"] == "saved":
        words = f"Saved for {where['for']} to pick up"
        mark, state = f'<span class="sent">{_ticks("sent")}{_esc(words)}</span>', "saved"
    else:
        words = "Delivering to the session" if where["now"] else "Sent, waiting to deliver"
        mark, state = f'<span class="sent">{_ticks("sent")}{_esc(words)}</span>', "sent"
    comment = f'<p class="said">{_esc(answer["comment"])}</p>' if answer.get("comment") else ""
    if answer.get("comments"):
        lines = "".join(
            f"<li><code>{_esc(change_view.comment_label(c))}</code> {_esc(c['text'])}</li>" for c in answer["comments"]
        )
        comment += f'<ul class="cmt-list">{lines}</ul>'
    via = answer.get("via")
    sent = " · ".join(bit for bit in (f"From {VIA.get(via, via)}" if via else "", _clock(answer.get("at"))) if bit)
    return (
        f'<section class="answered" data-ticks="{_esc(entry["id"])}:answer" data-state="{state}">'
        f'<h2>Your answer</h2><b>{_esc(_shown(entry, answer.get("value")))}</b>{comment}'
        f'<p class="status">{mark}<span>{_esc(sent)}</span></p></section>'
    )


def _followup_landed(entry: dict, event: dict) -> bool:
    """Whether the session has this follow-up."""
    delivery = entry.get("delivery") or {}
    return event["seq"] <= (delivery.get("delivered_seq") or 0) and event["seq"] not in (delivery.get("failed_seqs") or [])


def _followup_held(entry: dict) -> bool:
    """The session held the last follow-up, so no more nudges will be sent."""
    return entry["state"] != "undelivered" and _delivery_held(entry) and bool((entry.get("delivery") or {}).get("failed_seqs"))


def _thread(entry: dict, frame_origin: str = "", by_name: dict[str, dict] | None = None) -> str:
    events = entry.get("thread") or []
    if not events:
        return ""
    items = by_name if by_name is not None else {}

    def bubble(event: dict) -> str:
        when = f'<time>{_esc(_clock(event.get("at")))}</time>'
        if event.get("type") != "followup":
            page = "<small>New version of the picture above.</small>" if event.get("html") is not None else ""
            body = _reply_with_artifacts(event.get("text") or "", entry["id"], items, frame_origin)
            return f'<div class="msg agent">{body}{page}<span class="when">{when}</span></div>'
        state = "delivered" if _followup_landed(entry, event) else "sent"
        return (
            f'<div class="msg me" data-ticks="{_esc(entry["id"])}:f{event["seq"]}" data-state="{state}">'
            f'<span class="said">{_esc(event.get("text") or "")}</span><span class="when">{when}{_ticks(state)}</span></div>'
        )

    bubbles = "".join(bubble(event) for event in events)
    return f'<section class="thread" aria-label="Conversation"><h2>Conversation</h2>{bubbles}</section>'


_REVIEW_VERDICT = (
    ("worked", "Funcionou sozinha"),
    ("mixed", "Mais ou menos"),
    ("failed", "Não funcionou"),
)
_REVIEW_TAG = (
    ("context", "Faltou contexto"),
    ("digest", "Difícil de digerir"),
    ("visual-missing", "Faltou imagem, vídeo ou interação"),
    ("visual-noise", "O visual atrapalhou"),
    ("channel", "Canal errado"),
)


def _improve_facts(entry: dict) -> tuple[str | None, int, str]:
    """Where the entry's rewrite is (starting, running, waiting, failed…), its round, and why the last one failed."""
    imp = entry.get("improve") or {}
    rounds = imp.get("rounds") or []
    error = (rounds[-1].get("error") if rounds else None) or "could not rewrite entry"
    return imp.get("status"), imp.get("current_round") or len(rounds) or 1, error


def _improve_box(entry: dict, then: str) -> tuple[str, str, str]:
    """Split Improve button, live status notice, and feedback modal for open asks and non-archived posts.

    Its menu also holds Leave feedback, which stays available while a round runs."""
    if not improve.improvable(entry):
        return "", "", ""
    eid = _esc(entry["id"])
    imp_status, round_num, imp_error = _improve_facts(entry)
    running = imp_status in ("starting", "running", "waiting")
    dis = " disabled" if running else ""
    split_button = (
        '<div class="improve-split">'
        f'<form class="improve-form" method="post" action="/e/{eid}/improve{then}">'
        f'<button class="btn improve-main" type="submit"{dis}>Improve</button></form>'
        f'<button class="btn improve-toggle" type="button" aria-haspopup="menu" aria-expanded="false" '
        f'aria-label="More options" data-improve-menu>{_CHEVRON_DOWN}</button>'
        '<div class="improve-menu" hidden role="menu">'
        f'<button class="improve-choice" type="button" role="menuitem" data-open-improve{dis}>'
        "Improve with feedback…</button>"
        '<button class="improve-choice" type="button" role="menuitem" data-open-review>Leave feedback</button>'
        "</div></div>"
    )
    status_notice = ""
    if imp_status in ("starting", "running"):
        status_notice = (
            f'<p class="notice improve-status" role="status"><span class="spin" aria-hidden="true"></span>'
            f"Improving… (round {round_num})</p>"
        )
    elif imp_status == "waiting":
        status_notice = (
            f'<p class="notice improve-status" role="status"><span class="spin" aria-hidden="true"></span>'
            f"Improving… (round {round_num}) — waiting for the original session to reply.</p>"
        )
    elif imp_status == "failed":
        status_notice = (
            f'<p class="notice err improve-status" role="alert">Improve failed (round {round_num}): {_esc(imp_error)}</p>'
        )
    dialog = (
        f'<dialog class="review improve-dialog"><form method="post" action="/e/{eid}/improve{then}">'
        "<h2>Improve with feedback</h2>"
        '<p class="hint">Tell the crafter what is unclear, missing, or too wordy. It will rewrite this entry.</p>'
        '<textarea class="field" name="feedback" rows="4" placeholder="What is wrong or hard to follow?" '
        'aria-label="Improve feedback" required></textarea>'
        '<menu><button class="btn" type="button" data-close-improve>Cancel</button>'
        '<button class="btn primary" type="submit">Improve</button></menu></form></dialog>'
    )
    return split_button, status_notice, dialog


def _follow_dialog(entry: dict, then: str, ana_agent: str | None) -> str:
    """What Ask follow up opens: a message to the asker. The question stays open."""
    bits = (
        f"{_esc(ana_agent)} answers on its next run." if ana_agent else "The agent's reply shows on this page.",
        "The question stays open." if entry["kind"] == "ask" and entry["state"] == "open" else "",
    )
    return (
        f'<dialog class="review follow-dialog"><form method="post" action="/e/{_esc(entry["id"])}/followup{then}">'
        f'<h2>Ask follow up</h2><p class="hint">{" ".join(filter(None, bits))}</p>'
        '<textarea class="field" name="text" rows="4" placeholder="Message the agent" '
        'aria-label="Follow-up message" required></textarea>'
        '<menu><button class="btn" type="button" data-close-follow>Cancel</button>'
        '<button class="btn primary" type="submit">Send</button></menu></form></dialog>'
    )


def _review_box(entry: dict, then: str) -> tuple[str, str]:
    """The saved review's line and the modal Leave feedback opens. The review stays on the entry for later skill work."""
    review = entry.get("review") or {}
    verdict = review.get("verdict")
    tags = set(review.get("tags") or [])
    radios = "".join(
        f'<label class="opt"><input type="radio" name="verdict" value="{value}"'
        f'{" checked" if value == verdict else ""} required> {_esc(label)}</label>'
        for value, label in _REVIEW_VERDICT
    )
    checks = "".join(
        f'<label class="opt"><input type="checkbox" name="tag" value="{value}"'
        f'{" checked" if value in tags else ""}> {_esc(label)}</label>'
        for value, label in _REVIEW_TAG
    )
    saved = ""
    if verdict:
        label = dict(_REVIEW_VERDICT).get(verdict, verdict)
        note = (review.get("note") or "").strip()
        extra = f" — {_esc(note)}" if note else ""
        saved = f'<p class="review-saved">Última revisão: {_esc(label)}{extra}</p>'
    dialog = (
        f'<dialog class="review review-dialog"><form method="post" action="/e/{_esc(entry["id"])}/review{then}">'
        f"<h2>Revisar esta entrada</h2>"
        f'<p class="hint">Isto fica guardado para melhorar as skills. Não chama o agente.</p>'
        f'<div class="group" role="radiogroup" aria-label="A entrada se sustentou sozinha?"><p>A entrada se sustentou sozinha?</p>{radios}</div>'
        f'<div class="group"><p>O que falhou</p>{checks}</div>'
        f'<textarea class="field" name="note" rows="4" placeholder="O que manter ou mudar" aria-label="Nota da revisão">'
        f'{_esc(review.get("note") or "")}</textarea>'
        f'<menu><button class="btn" type="button" data-close-review>Cancelar</button>'
        f'<button class="btn primary" type="submit">Salvar</button></menu></form></dialog>'
    )
    return saved, dialog


def _source_identity(source: dict) -> str:
    return " · ".join(filter(None, (source["project"], source["id"])))


def _source_label(source: dict) -> str:
    return " ".join(filter(None, (_source_identity(source), source["title"])))


def _source_url(source: dict) -> str:
    """Where a source links: the asker's url, else an ana item's page in the ana panel, else nowhere.

    Worked out when the page is drawn, so entries stored before this link existed get it too.
    """
    if source.get("url"):
        return source["url"]
    if source.get("kind") != "ana-issue" or not source.get("project") or not source.get("id"):
        return ""
    panel = (os.environ.get("INBOX_ANA_PANEL_URL") or ANA_PANEL_URL).rstrip("/")
    return f"{panel}/#/issues/{quote(source['project'], safe='')}/{quote(source['id'], safe='')}"


def _explicit_path(entry: dict) -> tuple[list, bool]:
    """The entry's topic path, and whether the asker named it (a script, or --topic) rather than the registry."""
    path = grouping.path_of(entry)
    return path, bool(path and path[-1].get("explicit", bool((entry.get("asker") or {}).get("script"))))


def _working_on(entry: dict) -> str:
    """The intent the session was working on when it asked, shown under its pill (0181 R-13).

    Empty when it would repeat the session's own title or the item the question is about."""
    path, explicit = _explicit_path(entry)
    intent = path[-1].get("asked_from") if explicit else grouping.intent_of(path)
    if not intent:
        return ""
    name = grouping.name(intent)
    source = entry.get("source")
    said = [(entry.get("session_origin") or {}).get("title")]
    if source:
        said += [source["title"], _source_label(source)]
    return "" if name.strip().casefold() in {bit.strip().casefold() for bit in said if bit} else name


def _header_path(entry: dict) -> list[dict]:
    """A report's topic path, or a question's the asker named, root first."""
    path, explicit = _explicit_path(entry)
    return path if entry["kind"] != "ask" or (explicit and not entry.get("source")) else []


def _header_crumbs(entry: dict) -> str:
    """The topic path, among the meta lines under the title."""
    path = _header_path(entry)
    if not path:
        return ""
    items = "".join(f"<li>{_esc(grouping.name(node))}</li>" for node in path)
    return f'<nav class="crumbs" aria-label="Topic"><ol>{items}</ol></nav>'


def _on_topic(related: list[dict], vq: str = "", *, label: str = "On this topic") -> str:
    """The other entries on the same topic: title, state and age, each linking to its page."""
    if not related:
        return ""
    items = "".join(
        f'<li><a href="/e/{_esc(row["id"])}{_esc(vq)}"><b>{_esc(row["title"])}</b>'
        f'<span class="end">{_chip(row)}<time>{_esc(_ago(row.get("created_at")))}</time></span></a></li>'
        for row in related
    )
    return f'<section class="ontopic" aria-label="{label}"><h2>{label}</h2><ul>{items}</ul></section>'


def _blocker_group(entry: dict, blocked: list[dict]) -> list[dict]:
    """Every open question on this one's blocker, oldest first, as the feed's cluster row lists them."""
    return sorted([entry, *blocked], key=lambda row: (str(row.get("created_at") or ""), row["id"]))


def _blocker_notice(entry: dict, blocked: list[dict], vq: str = "") -> str:
    """Above the answer form: the answer also goes to every other question on the same blocker."""
    group = _blocker_group(entry, blocked)
    others = len(blocked)
    asks = "question waits" if others == 1 else "questions wait"
    return (
        f'<div class="notice blocker"><p>{others} other {asks} on the same blocker '
        f'(<code>{_esc(entry.get("blocker") or "")}</code>). Your answer goes to all {len(group)}.</p>'
        + _blocked_line(group, vq)
        + "</div>"
    )


def _follow_up(entry: dict) -> tuple[bool, str | None]:
    """Whether a follow-up has someone to go to, and the ana agent that reads it on its next run, when
    there is no session to send it to."""
    asker = entry.get("asker") or {}
    if asker.get("session_id"):
        return True, None
    agent = asker.get("agent") if entry["kind"] == "ask" and entry["state"] == "open" and asker.get("item") else None
    return bool(agent), agent


def _related_label(entry: dict) -> str:
    """What the entry's related ones have in common with it (store.related_entries)."""
    source = entry.get("source") or {}
    if not source or entry["kind"] != "ask":
        return "On this topic"
    return "On this issue" if source["kind"] in {"ana-issue", "github-issue"} else "On this source"


def _step(next_id: str | None, vq: str = "") -> str:
    """The Next button: the entry after this one in the feed, or Finish, back to the inbox, at the end. J presses it.

    Both keep the view, so walking the list never drops its filter."""
    if not next_id:
        return f'<a class="step" href="/{_esc(vq)}" title="Finish (J)">Finish{_CHECK}</a>'
    return f'<a class="step" href="/e/{_esc(next_id)}{_esc(vq)}" rel="next" title="Next (J)">Next{_CHEVRON}</a>'


def _entry_page(
    entry: dict, error: str | None = None, frame_origin: str | None = None, counts: tuple[int, int] = (0, 0),
    sidebar: list[dict] | None = None, next_id: str | None = None, related: list[dict] | None = None,
    qs: dict | None = None, projects: list[str] = (), intents: list[tuple[str, str]] = (), sort: str = "needs",
    blocked: list[dict] | None = None, comments: list[dict] | None = None,
    page_host: str | None = None, tab: str = "entry", tab_html: str | None = None,
) -> str:
    """One entry. sidebar is the feed, shown beside the entry on wide screens only.
    tab is the entry tab shown: entry, commits or changes (only for an entry with a change). tab_html is
    the Commits or Changes tab's content (change_view.commits_body or body); the page then shows it under
    the tabs instead of the entry's own material. On Changes the feed list starts hidden on a wide screen.
    comments: the line comments drafted on its change, listed above the answer buttons.
    blocked: the other open questions on this one's blocker (store.blocked_with); the answer goes to them too.

    qs is the view it was opened in (parse_qs form): the side list, the bar's pills and filters,
    Back, Next and Finish all keep it. page_host is the request's Host header: the frame never runs
    with that origin (_frame_sandbox)."""
    eid = _esc(entry["id"])
    vq = _vq(qs or {})
    # A form posts back with the next entry and the pane's view, so Next stays in the same filter.
    keep = _view(qs or {})
    if next_id:
        keep["next"] = next_id
    then = f"?{urlencode(keep)}" if keep else ""
    created = entry.get("created_at")
    # Each piece wraps as a unit, so a narrow screen never splits "3 min / ago".
    project = (entry.get("asker") or {}).get("project")
    project_name = _mapped_project_name(project) if project and not reach.origin_session_id(entry) else ""
    bits = (project_name, _clock(created), _ago(created))
    meta = " · ".join(f'<span class="nw">{_esc(bit)}</span>' for bit in bits if bit)
    # An urgent entry already carries the Urgent chip.
    activity = entry.get("class") == "activity"
    if entry["kind"] == "post":
        kind = "Run notice" if activity else "Report"
    else:
        kind = "Question" if entry.get("priority") == "urgent" else "Normal priority"
    body = ' class="entry split"' if sidebar is not None else ' class="entry"'
    if tab == "changes":
        # The Changes tab gives the diff the width: the list starts hidden (the pane script keeps that per tab).
        body = ' class="entry split chg-tab pane-collapsed"' if sidebar is not None else ' class="entry chg-tab"'
    body += f' data-entry="{eid}"'
    base = f"/e/{quote(entry['id'])}"
    delivery = entry.get("delivery") or {}
    # Unreachable and undelivered questions get a full-width Dismiss below; everything else still in the feed
    # gets the one in the bar's "…" menu. That menu also holds Leave feedback when there is no Improve menu for it.
    wide_dismiss = entry["kind"] == "ask" and (
        (entry["state"] == "undelivered" and not _dismissed(entry))
        or (entry["state"] == "open" and delivery.get("reachability") == "unreachable")
    )
    drop = _drop_form(entry, then) if not activity and _dismissable(entry) and not wide_dismiss else ""
    tabs, filters = _nav(qs or {}, intents, sort=sort, base=base, counts=counts)
    improve_split, improve_status, improve_dialog = _improve_box(entry, then)
    feedback = "" if improve_split else '<button class="btn" type="button" data-open-review>Leave feedback</button>'
    tools = filters + (_PANE_TOGGLE if sidebar is not None else "") + _more_menu(drop, feedback) + _step(next_id, vq)
    picker = _project_picker(qs or {}, projects, base)
    title = f"{TAB_TITLES[tab]} · {entry['title']}" if tab in TAB_TITLES else entry["title"]
    parts = [_HEAD.format(title=_esc(title), body=body), _bar(_back(vq), None, tools, tabs, picker)]
    entry, *listed = _with_session_origins([entry, *(sidebar or [])])
    if sidebar is not None and not any(row["id"] == entry["id"] for row in listed):
        # An answered entry has left the default feed; keep it in the pane so the page says where you are.
        listed = [entry, *listed]
    initials = _initials_for([entry, *listed], list(projects))
    if sidebar is not None:
        # The pane folds a blocker's questions into one row like the feed; it is current when this entry is in it.
        rows = "".join(
            _card(lead, pick=False, current=any(m["id"] == entry["id"] for m in members), vq=vq,
                  members=members, initials=initials)
            for lead, members in grouping.clusters(listed)
        )
        parts.append(
            '<div class="split-body"><nav class="pane" id="inbox-pane" aria-label="Inbox entries">'
            f'<ul class="list">{rows}</ul></nav>'
            f'<button type="button" class="pane-resize" aria-orientation="vertical" aria-label="Resize list"></button>'
            f'<button type="button" class="pane-scrim" aria-label="Close list" tabindex="-1"></button>'
        )
    parts.append("<main>")
    can_follow_up, ana_agent = _follow_up(entry)
    follow_button = '<button class="btn" type="button" data-open-follow>Ask follow up</button>' if can_follow_up else ""
    answering = entry["kind"] == "ask" and entry["state"] == "open"
    chips = "" if activity else _urgent(entry) + _chip(entry)
    pill = _session_pill(entry, detail=True)
    working_on = _working_on(entry) if entry["kind"] == "ask" else ""
    if working_on:
        pill += f'<p class="origin-intent">Working on: {_esc(working_on)}</p>'
    origin_meta = f'<div class="entry-origin">{pill}</div>' if pill else ""
    # Improve sits at the end of the chip line; on an unreachable question it joins the wide Dismiss below.
    actions_html = f'<div class="sub-actions">{improve_split}</div>' if improve_split and not wide_dismiss else ""
    # The title comes first; nothing sits above it (0181 R-11).
    parts.append(
        f'<h1 class="title">{_esc(entry["title"])}</h1>'
        + _links(entry)
        + f'<p class="meta who">{_avatar(entry, small=True, initials=initials)}<span>{meta}</span></p>'
        + origin_meta
        + _header_crumbs(entry)
        + f'<div class="meta sub">{chips}<span>{_esc(kind)} · {_copy_id(entry["id"])}</span>{actions_html}</div>'
    )
    review_saved, review_dialog = _review_box(entry, then)
    improve_dialog += review_dialog  # both open from the header's menus, so they go wherever the header goes
    parts.append(review_saved)
    if error:
        parts.append(f'<p class="notice err" role="alert">{_esc(error)}</p>')
    if improve_status:
        parts.append(improve_status)
    change = entry.get("change")
    if change:
        summary = changes.summary(change)
        parts.append(change_view.tabs(entry["id"], tab, summary, _view(qs or {})))
        if tab_html is not None:
            parts.append(tab_html)
            parts.append(improve_dialog)
            parts.append("</main>" + ("</div>" if sidebar is not None else "") + _SCRIPT)
            return "".join(parts)
        parts.append(change_view.header(entry["id"], change, summary, view_link=False))
    origin = (frame_origin or _frame_origin()).rstrip("/")
    items = entry.get("artifacts") or []
    by_name = {item["name"]: item for item in items}

    def text(field: str) -> str:
        return _md_with_artifacts(entry[field], entry["id"], by_name, origin) if entry.get(field) else ""

    parts.append(_summary(entry, text("summary")))
    # The material the answer acts on, right under the summary and never folded (0181). A post has no answer:
    # what it shows comes first, then the digest as its body, then the fold (0205).
    post = entry["kind"] == "post"
    material = [f'<div class="md digest">{text("digest")}</div>'] if entry.get("digest") else []
    material.append(_fold(text("context"), text("detail"), post=post))
    if not post:
        parts.extend(material)
    # The html page, then every file nothing places, open above the answer (0191). Each file shows once.
    has_frame, framed, loose = _file_places(entry)
    if has_frame:
        can_answer = answering and delivery.get("reachability") != "unreachable"
        parts.append(_figure(entry, items, framed, origin, page_host, can_answer))
    parts.append(_unplaced(entry["id"], loose, origin))
    if post:
        parts.extend(material)
    parts.append(_answered(entry))
    if entry["kind"] == "ask" and entry["state"] == "undelivered":
        if _delivery_held(entry):
            parts.append(_held_delivery_notice(entry["id"]))
        if not _dismissed(entry):
            # The answer already failed to land; dismiss only hides it from the feed.
            parts.append(_dismiss_form(entry["id"], then))
    if entry["kind"] == "ask" and entry["state"] == "open":
        delivery = entry.get("delivery") or {}
        parts.append(_closed_notice(delivery))
        if blocked:
            parts.append(_blocker_notice(entry, blocked, vq))
        # Unreachable: Improve and Dismiss only — no disabled answer form competing with the way out.
        if delivery.get("reachability") == "unreachable":
            parts.append(f'<div class="dismiss-actions">{improve_split}{_dismiss_form(entry["id"], then)}</div>')
        else:
            # Held keeps the form visible but disabled so he can wait; live/resumable answer normally.
            closed = " disabled" if delivery.get("reachability") in CLOSED_REACH else ""
            control = entry.get("control") or {}
            ids = [opt.get("id") for opt in control.get("options") or []]
            if control.get("type") == "approve" and change:
                hint = "Note (needed to request changes without line comments)"
            elif control.get("type") == "approve":
                hint = "Comment (a reason is required to revise)"
            elif control.get("type") == "choice" and "other" not in ids:
                hint = "Comment (this alone is the reply)"
            else:
                hint = "Comment (optional)"
            # Outside the fieldset, so a held session can still be asked for the missing text.
            clarify = ""
            if can_follow_up:
                clarify = (
                    '<div class="pair clarify">'
                    f'<button class="btn" type="submit" formaction="/e/{eid}/followup{then}" name="clarify" value="more">More info</button>'
                    f'<button class="btn" type="submit" formaction="/e/{eid}/followup{then}" name="clarify" value="simpler">Simplify</button>'
                    f"{follow_button}</div>"
                )
                follow_button = ""
            drafted = change_view.comment_list(entry["id"], comments or []) if change else ""
            parts.append(
                f'<form method="post" action="/e/{eid}/answer{then}"><fieldset{closed}><legend>Your answer</legend>'
                f"{_control_fields(control)}{drafted}"
                f"{_comment_field(hint)}"
                f"{_control_buttons(control, change=bool(change))}</fieldset>{clarify}</form>"
            )
    if _followup_held(entry):
        parts.append(_held_delivery_notice(entry["id"], followup=True))
    if follow_button:
        parts.append(f'<div class="pair clarify alone">{follow_button}</div>')
    parts.append(_thread(entry, origin, by_name))
    if can_follow_up:
        parts.append(_follow_dialog(entry, then, ana_agent))
    parts.append(improve_dialog)
    parts.append(_viewer_dialog())
    parts.append(_on_topic(related or [], vq, label=_related_label(entry)))
    parts.append("</main>" + ("</div>" if sidebar is not None else "") + _SCRIPT)
    return "".join(parts)


def _change_answer(entry: dict, comments: list[dict], then: str = "") -> str:
    """The answer form under the diff, with the line comments listed above its buttons. then is the
    list's view and Next as a query string, as on the Entry tab's form."""
    control = entry.get("control") or {}
    delivery = entry.get("delivery") or {}
    closed = " disabled" if delivery.get("reachability") in CLOSED_REACH else ""
    hint = "Note (needed to request changes without line comments)" if control.get("type") == "approve" else "Comment (optional)"
    return (
        f'{_closed_notice(delivery)}<form class="chg-answer" method="post" action="/e/{_esc(quote(entry["id"]))}/answer{_esc(then)}">'
        f'<fieldset{closed}><legend>Your answer</legend>{_control_fields(control)}'
        f'{change_view.comment_list(entry["id"], comments)}'
        f'{_comment_field(hint, "Note")}'
        f"{_control_buttons(control, change=True)}</fieldset></form>"
    )


def _commits_tab(entry: dict, qs: dict) -> str:
    """The Commits tab's content: the change's commits, each with its own size."""
    change = entry["change"]
    summary = changes.summary(change)
    sizes = {} if summary.missing or summary.base_missing else changes.commit_sizes(change)
    return change_view.commits_body(entry, summary, sizes, ago=_ago, keep=_view(qs))


def _changes_tab(
    entry: dict, sha: str | None, comments: list[dict], qs: dict, cookie_header: str | None,
    next_id: str | None = None,
) -> tuple[str, list[str]]:
    """The Changes tab's content and the Set-Cookies of the view choices this request picked.
    Line comments while the question is open and its session can still get the answer."""
    change = entry["change"]
    open_ask = entry["kind"] == "ask" and entry["state"] == "open"
    summary = changes.summary(change)
    diff = None if summary.missing or summary.base_missing else changes.diff(change, sha)
    commenting = open_ask and diff is not None and (entry.get("delivery") or {}).get("reachability") != "unreachable"
    view, view_cookie = _choice(qs, cookie_header, "view", DIFF_VIEW_COOKIE, DIFF_VIEWS, "unified")
    files, files_cookie = _choice(qs, cookie_header, "files", DIFF_FILES_COOKIE, ("open", "closed"), "open")
    drafts = comments if open_ask else []
    keep = _view(qs)
    then = urlencode({**keep, **({"next": next_id} if next_id else {})})
    form = _change_answer(entry, drafts, f"?{then}" if then else "") if commenting else ""
    inner = change_view.body(
        entry, summary, diff, commit=sha, comments=drafts, commenting=commenting, ago=_ago, answer_form=form,
        view=view, files_open=files == "open", keep=keep,
    )
    return inner, [c for c in (view_cookie, files_cookie) if c]


TOPIC_CHIP = {"open": ("Open", "blue"), "done": ("Done", "grey"), "parked": ("Parked", "grey"), "forked": ("Not picked up", "amber")}
SESSION_CHIP = {"live": ("Live", "green"), "idle": ("Idle", "grey"), "ended": ("Ended", "grey"), "unknown": ("Unknown", "grey")}
LINE_LABEL = {
    "intent": "Intent set", "adopt": "Picked up", "topic": "Opened", "forked": "Forked off", "fork": "Forked",
    "asked": "Asked", "posted": "Posted", "answered": "Answered", "closed": "Closed", "done": "Done", "parked": "Parked",
    "finished": "Finished", "discussed": "Discussed", "decided": "Decided",
}
_TWISTY = (
    '<svg class="tw" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true"><path d="M7.5 4.5 13 10l-5.5 5.5"/></svg>'
)


def _pill(label: str, tone: str) -> str:
    """A chip in one tone. Green, amber and red report a state, so they carry the dot."""
    dot = "<i></i>" if tone in ("green", "amber", "red") else ""
    return f'<span class="chip {tone}">{dot}{_esc(label)}</span>'


def _many(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _counts(view: topic_graph.View) -> str:
    """What's open under an intent, e.g. "2 open topics · 1 question waiting"."""
    bits = []
    if view.open_topics():
        bits.append(_many(view.open_topics(), "open topic"))
    if view.questions():
        bits.append(_many(view.questions(), "question") + " waiting")
    if view.stray_forks():
        bits.append(_many(view.stray_forks(), "fork") + " not picked up")
    if view.parked():
        bits.append(f"{view.parked()} parked")
    return " · ".join(bits)


def _owners(view: topic_graph.View) -> str:
    """The sessions that hold this intent: engine, short id, state, and how to resume one that isn't live."""
    items = []
    for session in view.owners:
        command = None if session["live"] else topic_graph.resume_command(session)
        code = f'<code class="cmd">{_esc(command)}</code>' if command else ""
        items.append(
            f'<li><span>{_esc(session["agent_type"])} · <span class="id" title="{_esc(session["session_id"])}">'
            f'{_esc(session["session_id"][:8])}</span></span>{_pill(*SESSION_CHIP[session["state"]])}{code}</li>'
        )
    return f'<ul class="sess" aria-label="Sessions">{"".join(items)}</ul>' if items else ""


def _timeline(view: topic_graph.View) -> str:
    """The node's events in order. A line about an inbox entry links to its page."""
    items = []
    for line in view.lines:
        label = _esc(LINE_LABEL.get(line.event, line.event.capitalize()))
        text = f' <span class="tx">{_esc(line.text)}</span>' if line.text else ""
        via = f' <span class="via">via {_esc(VIA.get(line.via, line.via))}</span>' if line.via else ""
        inner = f"<span><b>{label}</b>{text}{via}</span><time>{_esc(_clock(line.at))}</time>"
        if line.entry:
            items.append(f'<li class="go"><a href="/e/{_esc(quote(line.entry, safe=""))}">{inner}</a></li>')
        else:
            items.append(f"<li>{inner}</li>")
    return f'<ol class="tl" aria-label="Timeline">{"".join(items)}</ol>' if items else ""


def _tree_node(view: topic_graph.View, seen: set[str]) -> str:
    """One intent or topic: a summary row that opens to its sessions, its timeline and the nodes under it.

    seen holds the ids already rendered: a forked topic can show twice, and only its first row takes the id
    (the anchor a /topics#<id> link opens)."""
    intent = view.kind == "intent"
    deep = (
        f'<span class="deep" title="Level {view.depth}">↳ {view.depth}</span>'
        if view.depth > topic_graph.MAX_INDENT else ""
    )
    if intent:
        owner = view.owners[0] if view.owners else None
        if view.status == "forked":
            chips = _pill(*TOPIC_CHIP["forked"])
        else:
            chips = _pill(*SESSION_CHIP[owner["state"]]) if owner else ""
        project = Path(owner["directory"]).name if owner and owner["directory"] else ""
        bits = [project, owner["agent_type"] if owner else "", _counts(view)]
        waiting = view.questions()
        opened = not view.finished()
    else:
        chips = _pill(*TOPIC_CHIP[view.status])
        bits = []
        waiting = len(view.waiting)
        opened = view.needs_you()
    if waiting:
        chips += _pill(f"{waiting} to answer", "blue")
    meta = " · ".join(_esc(bit) for bit in bits if bit)
    summary = (
        f"<summary>{_TWISTY}<b>{deep}{_esc(view.title)}</b><time>{_esc(_ago(view.opened_at))}</time>"
        + (f"<small>{meta}</small>" if meta else "")
        + f'<span class="chips">{chips}</span></summary>'
    )
    anchor = "" if view.id in seen else f' id="{_esc(view.id)}"'
    seen.add(view.id)
    inside = (_owners(view) if intent else "") + _timeline(view)
    if view.children:
        flat = " flat" if view.depth + 1 > topic_graph.MAX_INDENT else ""
        inside += f'<ul class="kids{flat}">' + "".join(_tree_node(child, seen) for child in view.children) + "</ul>"
    return (
        f'<li class="node {view.kind}" data-topic="{_esc(view.id)}" data-depth="{view.depth}"{anchor}>'
        f'<details{" open" if opened else ""}>{summary}<div class="nbody">{inside}</div></details></li>'
    )


def _topics_page(
    views: list[topic_graph.View] | None, finished: bool,
    counts: tuple[int, int] = (0, 0), since: tuple[int, str] | None = None,
) -> str:
    """The Topics tab: every intent and what's under it, as an outline. views is None when the registry didn't answer."""
    if views is None:
        body = '<p class="notice warn">The agent registry didn\'t answer, so the topics can\'t be shown. Reload to try again.</p>'
    else:
        shown, done = topic_graph.order(views)
        listed = shown + done if finished else shown
        seen: set[str] = set()
        body = ('<ul class="tree">' + "".join(_tree_node(view, seen) for view in listed) + "</ul>") if listed else ""
        if done:
            href, label = ("/topics?finished=0", "Hide finished") if finished else ("/topics?finished=1", f"Show finished ({len(done)})")
            body += f'<p class="more"><a class="btn" href="{href}">{label}</a></p>'
        if not listed:
            empty = "Nothing in flight</b>Every intent here is finished." if done else "No topics yet</b>Sessions that set an intent show up here."
            body = f'<p class="empty"><b>{empty}</p>' + body
    return (
        _HEAD.format(title="Topics", body="")
        + _bar("<h1>Inbox</h1>", since, tabs=_tabs("/topics", counts=counts))
        + "<main>"
        + body
        + "</main>"
        + _SCRIPT
    )


def tab_counts(conn, project: str | None = None) -> tuple[int, int]:
    """Counts for To answer (open questions answerable now) and Updates (unread posts)."""
    scoped = store.stored_projects_for(conn, project) if project else None
    if project and not scoped:
        return (0, 0)
    where_proj = " AND project = ANY(%s)" if scoped else ""
    params = (scoped,) if scoped else ()
    row = conn.execute(
        f"""
        SELECT
            count(*) FILTER (
                WHERE kind = 'ask' AND state = 'open'
                  AND COALESCE(delivery->>'reachability', '') NOT IN ('held', 'unreachable')
            ) AS to_answer,
            count(*) FILTER (WHERE kind = 'post' AND state = 'unread') AS updates
        FROM entries
        WHERE state IN ('open', 'unread'){where_proj}
        """,
        params,
    ).fetchone()
    return (row["to_answer"], row["updates"]) if row else (0, 0)


def new_since_count(conn, since: datetime | None, project: str | None = None) -> int:
    """Active entries created after `since`, scoped to `project` when picked."""
    if since is None:
        return 0
    scoped = store.stored_projects_for(conn, project) if project else None
    if project and not scoped:
        return 0
    where_proj = " AND project = ANY(%s)" if scoped else ""
    params: list = [since, list(ACTIVE_STATES)]
    if scoped:
        params.append(scoped)
    row = conn.execute(
        f"""
        SELECT count(*) AS n FROM entries
        WHERE created_at > %s
          AND state = ANY(%s)
          AND delivery->>'dismissed' IS DISTINCT FROM 'true'{where_proj}
        """,
        params,
    ).fetchone()
    return row["n"] if row else 0


def dismiss(conn, entry_id: str) -> None:
    """Clear an entry from the feed. A report is archived. An open question is withdrawn, so its waiter
    and the waiting count clear (hiding it alone would leave it open). Any other question is marked
    dismissed: it leaves the feed and stays in History."""
    try:
        entry_id = store.canonical_id(conn, entry_id)
    except NotFoundError:
        raise NotFoundError(f"no entry {entry_id}")
    row = conn.execute("SELECT id, kind, state, delivery FROM entries WHERE id = %s", (entry_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"no entry {entry_id}")
    if row["state"] in HIDDEN_STATES:
        raise ValidationError(f"{entry_id} is already {row['state']}")
    if _dismissed(row):
        raise ValidationError(f"{entry_id} is already dismissed")
    if row["kind"] == "post":
        store.archive(conn, entry_id)
        return
    if row["state"] == "open":
        store.withdraw(conn, entry_id, note_later=True)
        return
    with conn.transaction():
        locked = conn.execute("SELECT delivery FROM entries WHERE id = %s FOR UPDATE", (entry_id,)).fetchone()
        delivery = dict(locked["delivery"] or {})
        delivery["dismissed"] = True
        conn.execute(
            "UPDATE entries SET delivery = %s, updated_at = now() WHERE id = %s",
            (Jsonb(delivery), entry_id),
        )


class InboxHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:
        self._route("GET")

    def do_POST(self) -> None:
        self._route("POST")

    def _route(self, method: str) -> None:
        if not _authorized(self):
            self._fail(403, "tailnet login required")
            return
        if not _same_site(self):
            self._fail(403, "cross-site request refused")
            return
        try:
            self._dispatch(method)
        except NotFoundError as exc:
            self._fail(404, str(exc))
        except StoreError:
            self._fail(503, "store unreachable")

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        from agent_inbox.boot import ready
        if not ready.is_set():
            if method == "GET" and path == "/":
                self._html(
                    200,
                    "<!doctype html>\n<meta charset=\"utf-8\">\n"
                    "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
                    "<title>Inbox</title>\n"
                    "<p>Updating inbox entry ids.</p>\n",
                )
                return
            self._fail(503, "inbox is updating entry ids")
            return
        if path.startswith("/api/"):
            self._api(method, path, qs)
            return
        if method == "GET" and path in _ICONS:
            filename, content_type = _ICONS[path]
            self._bytes(200, (_ICON_DIR / filename).read_bytes(), content_type)
            return
        if method == "GET" and path == "/events":
            self._events()
            return
        if method == "GET" and path.startswith(webapp.ASSETS):
            self._asset(path)
            return
        if method == "GET" and "project" in qs and (path == "/" or re.fullmatch(r"(/next)?/e/[^/]+", path)):
            # The picker, or a link that names a project: remember it, then show the page without it,
            # so a live reload or an old tab never puts back a project picked away since.
            _, cookie = _project_choice(qs, None)
            rest = urlencode([(key, value) for key, values in qs.items() if key != "project" for value in values])
            self._redirect(path + (f"?{rest}" if rest else ""), cookie)
            return
        if method == "GET" and path == "/":
            group, group_cookie = _group_choice(qs, self.headers.get("Cookie"))
            sort, sort_cookie = _sort_choice(qs, self.headers.get("Cookie"))
            after = _query_value(qs, "after")
            since, seen_cookie = _seen_choice(self.headers.get("Cookie"))
            with db.connect() as conn:
                from agent_inbox.notify import urgent_counts
                projects = store.list_picker_projects(conn)
                project, _ = _project_choice({}, self.headers.get("Cookie"), projects)
                qs = _scoped(qs, project)
                if _query_value(qs, "activity") == "1":
                    activity = store.activity_runs(conn, project)
                    self._html(200, _activity_page(activity, qs, tab_counts(conn, project), projects))
                    return
                rows, next_cursor = load_feed_page(conn, qs, sort, after=after)
                # The intent filter offers the intents in the view before it narrows it.
                intents = load_feed_intents(conn, qs, sort)
                banner, counts = urgent_counts(conn, project), tab_counts(conn, project)
                new_n = new_since_count(conn, since, project)
                since_info = (new_n, _hour(since)) if (since and new_n > 0) else None
            cookies = [c for c in (group_cookie, sort_cookie, None if after else seen_cookie) if c]
            self._html(200, _feed_page(
                rows, qs, banner=banner, counts=counts, since=since_info, projects=projects, intents=intents,
                group=group, sort=sort, next_cursor=next_cursor,
            ), cookie=cookies)
            return
        if method == "GET" and path == "/topics":
            finished, cookie = _finished_choice(qs, self.headers.get("Cookie"))
            since, _ = _seen_choice(self.headers.get("Cookie"))
            # The registry call runs before the store connection opens, so a slow registry never holds one.
            tree = topics.graph()
            with db.connect() as conn:
                views = None
                if tree is not None:
                    views = topic_graph.build(tree, store.entry_states(conn, topic_graph.asked_entries(tree)))
                # The outline is every project's; the counts, like every tab's, are the picked project's.
                project, _ = _project_choice({}, self.headers.get("Cookie"), store.list_picker_projects(conn))
                new_n = new_since_count(conn, since, project)
                since_info = (new_n, _hour(since)) if (since and new_n > 0) else None
                self._html(200, _topics_page(views, finished, counts=tab_counts(conn, project), since=since_info), cookie=cookie)
            return
        match = re.fullmatch(r"(/next)?/e/([^/]+)", path)
        if method == "GET" and match:
            page = webapp.page()
            if page is None and not match.group(1):
                self._show(match.group(2), 200, None, _query_value(qs, "next"), qs)
            else:
                self._app(page, match.group(2), qs)
            return
        art = re.fullmatch(r"/e/([^/]+)/a/([^/]+)", path)
        if method == "GET" and art:
            self._artifact_text(unquote(art.group(1)), unquote(art.group(2)))
            return
        match = re.fullmatch(r"/e/([^/]+)/(change|commits)", path)
        if method == "GET" and match:
            tab = "changes" if match.group(2) == "change" else "commits"
            self._show(unquote(match.group(1)), 200, None, _query_value(qs, "next"), qs, tab=tab)
            return
        match = re.fullmatch(r"/e/([^/]+)/comments", path)
        if method == "POST" and match:
            self._comment(unquote(match.group(1)))
            return
        match = re.fullmatch(r"/e/([^/]+)/read", path)
        if method == "POST" and match:
            self._mark_read(unquote(match.group(1)))
            return
        match = re.fullmatch(r"/e/([^/]+)/rating", path)
        if method == "POST" and match:
            self._rating(unquote(match.group(1)))
            return
        match = re.fullmatch(r"/e/([^/]+)/(answer|followup|dismiss|review|improve)", path)
        if method == "POST" and match:
            self._post_entry(match.group(1), match.group(2), _query_value(qs, "next"), qs)
            return
        if method == "POST" and path == "/batch":
            self._batch(qs)
            return
        self._bytes(404, b"not found", "text/plain; charset=utf-8")

    def _api(self, method: str, path: str, qs: dict) -> None:
        """The read-only JSON of the feed and of one entry (api.py). GET only, and no CORS header:
        another origin's page can send the request and never read the answer."""
        from agent_inbox import api
        if method != "GET":
            self._json(405, {"error": "read only"}, {"Allow": "GET"})
            return
        match = re.fullmatch(r"/api/e/([^/]+)", path)
        if path == "/api/feed":
            self._json(200, api.feed(qs, self.headers.get("Cookie")))
        elif match:
            self._json(200, api.entry(unquote(match.group(1)), self.headers.get("Host")))
        else:
            self._fail(404, "not found")

    def _app(self, page: bytes | None, entry_id: str, qs: dict) -> None:
        """An entry's page, the React app. It reads the entry from /api by the address it is at, so the page
        itself is the same for every entry, and says there when the entry does not exist.
        With no build, /e/<id> is the page that _show writes, and /next/e/<id> says what is missing."""
        if page is None:
            self._bytes(503, webapp.NOT_BUILT.format(entry=f"/e/{entry_id}").encode(), "text/plain; charset=utf-8")
            return
        _, sort = _sort_choice(qs, self.headers.get("Cookie"))
        # Asked again each time: a new build has new file names, and an old page would ask for the old ones.
        self._bytes(200, page, "text/html; charset=utf-8", sort, {"Cache-Control": "no-cache"})

    def _asset(self, path: str) -> None:
        found = webapp.asset(path)
        if found is None:
            self._bytes(404, b"not found", "text/plain; charset=utf-8")
            return
        # The name carries a hash of the content, so a file never changes under its name.
        self._bytes(200, *found, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    def _mark_read(self, entry_id: str) -> None:
        """Mark a report read, for the React page: it reads the entry from /api, which changes nothing.
        Anything but a report he can still read is left as it is."""
        self._form()
        with db.connect() as conn:
            entry = store.get_entry(conn, entry_id)
            if entry["kind"] == "post" and entry["state"] == "unread" and entry.get("class") != "activity":
                entry = store.mark_read(conn, entry["id"])
        self._json(200, {"state": entry["state"]})

    def _artifact_text(self, entry_id: str, name: str) -> None:
        """Bounded UTF-8 text from the entry's stored artifacts only; never reads disk."""
        with db.connect() as conn:
            try:
                entry_id = store.canonical_id(conn, entry_id)
            except NotFoundError:
                self._bytes(404, b"not found", "text/plain; charset=utf-8")
                return
            result = artifacts.read_text_preview(conn, entry_id, name)
        if result is None:
            self._bytes(404, b"not found", "text/plain; charset=utf-8")
            return
        text, total_size, truncated = result
        payload = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "private, no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
        self.send_header("X-Artifact-Size", str(total_size))
        self.send_header("X-Artifact-Truncated", "1" if truncated else "0")
        self.end_headers()
        self.wfile.write(payload)

    def _show(
        self, entry_id: str, status: int, error: str | None, after: str | None = None, qs: dict | None = None,
        tab: str = "entry",
    ) -> None:
        """An entry page written here: a change's Commits and Changes tabs, the page that says why a form was
        refused, and the Entry tab while the React app is not built. The Changes tab
        (/e/<id>/change: the whole branch against its target, or ?commit= one of its commits)."""
        view = {key: values for key, values in (qs or {}).items() if key in VIEW_KEYS}
        sort, cookie = _sort_choice(qs or {}, self.headers.get("Cookie"))
        with db.connect() as conn:
            projects = store.list_picker_projects(conn)
            project, _ = _project_choice({}, self.headers.get("Cookie"), projects)
            view = _scoped(view, project)
            spec = _feed_spec(view, sort)
            canonical = store.canonical_id(conn, entry_id)
            if canonical != entry_id:
                query = urlencode([(k, v) for k, values in (qs or {}).items() for v in values], doseq=True)
                suffix = TAB_PATHS.get(tab, "")
                self._redirect(f"/e/{quote(canonical)}{suffix}" + (f"?{query}" if query else ""))
                return
            entry_id = canonical
            # Check the feed before opening marks a report read, so the entry keeps its place in it.
            pre_entry = store.get_entry(conn, entry_id)
            sha = None
            if tab in TAB_PATHS and not pre_entry.get("change"):
                raise NotFoundError(f"{entry_id} has no change")
            if tab == "changes":
                change = pre_entry["change"]
                commit = _query_value(qs or {}, "commit")
                sha = changes.in_range(change, commit) if commit else None
                if commit and not sha:
                    raise NotFoundError(f"{commit} is not a commit of this change")
            if pre_entry.get("class") == "activity":
                view = {**view, "activity": ["1"]}
                self._html(status, _entry_page(
                    pre_entry, error, _frame_origin(self.headers.get("Host")), tab_counts(conn, project),
                    qs=view, projects=projects, page_host=self.headers.get("Host"),
                ))
                return
            in_view = store.entry_in_feed(conn, entry_id, **spec["where"])
            first_page = load_feed(conn, view, sort, limit=FEED_PAGE_SIZE)
            # The intent filter offers the intents in the view before it narrows it, as on the feed.
            intents = load_feed_intents(conn, view, sort)
            entry = pre_entry
            if entry["kind"] == "post" and entry["state"] in ("unread", "read"):
                store.mark_read(conn, entry_id)
                entry = store.get_entry(conn, entry_id)
            pos = next((i for i, row in enumerate(first_page) if row["id"] == entry_id), None)
            if pos is not None:
                listed = [entry if row["id"] == entry_id else row for row in first_page]
                if pos + 1 < len(first_page):
                    default_next = first_page[pos + 1]["id"]
                elif len(first_page) == FEED_PAGE_SIZE:
                    tail = store.list_entries(conn, **spec["where"], order=spec["order"], after=pre_entry, limit=1)
                    default_next = tail[0]["id"] if tail else None
                else:
                    default_next = None
            elif in_view:
                next_rows = store.list_entries(
                    conn, **spec["where"], order=spec["order"], after=pre_entry, limit=FEED_PAGE_SIZE,
                )
                listed = [entry, *next_rows]
                default_next = next_rows[0]["id"] if next_rows else None
            else:
                listed = [entry, *first_page]
                default_next = first_page[0]["id"] if first_page else None
            if after and after != entry_id and store.entry_in_feed(conn, after, **spec["where"]):
                next_id = after
            else:
                next_id = default_next
            counts, related = tab_counts(conn, project), store.related_entries(conn, entry)
            blocked = store.blocked_with(conn, entry)
            comments = store.list_comments(conn, entry_id) if entry.get("change") and entry["kind"] == "ask" else []
        cookies = [cookie] if cookie else []
        tab_html = None
        if tab == "changes":
            tab_html, picked = _changes_tab(entry, sha, comments, qs or {}, self.headers.get("Cookie"), next_id)
            cookies += picked
        elif tab == "commits":
            tab_html = _commits_tab(entry, qs or {})
        self._html(status, _entry_page(
            entry, error, _frame_origin(self.headers.get("Host")), counts, sidebar=listed,
            next_id=next_id, related=related, qs=view, projects=projects, intents=intents, sort=sort,
            blocked=blocked, comments=comments, page_host=self.headers.get("Host"), tab=tab, tab_html=tab_html,
        ), cookie=cookies or None)

    def _comment(self, entry_id: str) -> None:
        """Save, edit or delete one line comment on an open change question; answer with them all."""
        form = self._form()
        first = lambda key: (form.get(key) or [""])[0]
        status, payload = 200, {}
        try:
            with db.connect() as conn:
                entry_id = store.canonical_id(conn, entry_id)
                if first("action") == "delete":
                    payload = {"comments": store.delete_comment(conn, entry_id, first("id"))}
                elif first("action") == "save":
                    payload = {"comments": store.save_comment(
                        conn, entry_id, path=first("path"), side=first("side"), start=first("start"),
                        end=first("end"), commit=first("commit"), text=first("text"), comment_id=first("id") or None,
                        whole=first("whole") or None,
                    )}
                else:
                    raise ValidationError("action must be save or delete")
        except ValidationError as exc:
            status, payload = 400, {"error": str(exc)}
        except ConflictError as exc:
            status, payload = 409, {"error": str(exc)}
        except NotFoundError as exc:
            status, payload = 404, {"error": str(exc)}
        self._bytes(status, json.dumps(payload).encode(), "application/json")

    def _rating(self, entry_id: str) -> None:
        """Save or clear the thumbs on an entry's summary."""
        form = self._form()
        status, payload = 200, {}
        try:
            with db.connect() as conn:
                saved = store.rate_summary(
                    conn, store.canonical_id(conn, entry_id), (form.get("rating") or [""])[0], (form.get("mark") or [""])[0],
                )
                payload = {"summary_rating": saved}
        except ValidationError as exc:
            status, payload = 400, {"error": str(exc)}
        except ConflictError as exc:
            status, payload = 409, {"error": str(exc)}
        except NotFoundError as exc:
            status, payload = 404, {"error": str(exc)}
        self._bytes(status, json.dumps(payload).encode(), "application/json")

    def _post_entry(
        self, entry_id: str, action: str, after: str | None = None, qs: dict | None = None,
    ) -> None:
        form = self._form()
        view = {key: values for key, values in (qs or {}).items() if key in VIEW_KEYS}
        done: dict = {}
        try:
            with db.connect() as conn:
                entry_id = store.canonical_id(conn, entry_id)
                if action == "answer":
                    entry = store.get_entry(conn, entry_id)
                    values = form.get("value") or []
                    control = entry.get("control") or {}
                    value = values if control.get("type") == "multi" else (values[0] if values else "")
                    # A question on a shared blocker answers every open question on it at once.
                    done = store.answer_blocker(
                        conn, entry_id, value,
                        comment=(form.get("comment") or [""])[0],
                        via="web",
                    )
                    if after in done["answered"]:
                        after = None
                elif action == "dismiss":
                    dismiss(conn, entry_id)
                elif action == "review":
                    store.save_review(
                        conn, entry_id,
                        (form.get("verdict") or [""])[0],
                        (form.get("note") or [""])[0],
                        form.get("tag") or [],
                    )
                elif action == "improve":
                    improve.request_improve(conn, entry_id, feedback=(form.get("feedback") or [""])[0])
                else:
                    kind = (form.get("clarify") or [""])[0]
                    text = clarify_text(kind, entry_id) if kind else (form.get("text") or [""])[0]
                    store.add_followup(conn, entry_id, text, via="web")
        except (ConflictError, ValidationError) as exc:
            status = 409 if isinstance(exc, ConflictError) else 400
            if self._wants_json():
                self._json(status, {"error": str(exc)})
            else:
                self._show(entry_id, status, str(exc), after, view)
            return
        if self._wants_json():
            # The React page stays where it is and works out where to go: it needs only what was done.
            self._json(200, {"answered": done.get("answered", [])})
            return
        # Answer and dismiss walk on: the form already carried the next feed row (or none → Finish).
        # A follow-up leaves the question open, so stay on this entry.
        # The project is not kept: the picker's cookie scopes the page it lands on.
        keep = urlencode(_view(view), doseq=False)
        if action in ("answer", "dismiss"):
            if after:
                self._redirect(f"/e/{quote(after)}" + (f"?{keep}" if keep else ""))
            else:
                self._redirect("/" + (f"?{keep}" if keep else ""))
            return
        query = urlencode({**_view(view), **({"next": after} if after else {})}, doseq=False)
        self._redirect(f"/e/{quote(entry_id)}" + (f"?{query}" if query else ""))

    def _batch(self, qs: dict) -> None:
        """Withdraw or dismiss the ticked rows, then back to the feed in the view they were ticked in."""
        view = {key: values for key, values in qs.items() if key in VIEW_KEYS}
        form = self._form()
        action = (form.get("action") or [""])[0]
        applied = 0
        errors: list[str] = []
        with db.connect() as conn:
            # A clustered row ticks every question on its blocker as one comma-joined value.
            picked = [part for value in form.get("id") or [] for part in value.split(",") if part]
            for entry_id in dict.fromkeys(picked):
                try:
                    if action == "withdraw":
                        store.withdraw(conn, entry_id, note_later=True)
                    elif action == "dismiss":
                        dismiss(conn, entry_id)
                    else:
                        raise ValidationError("action must be withdraw or dismiss")
                    applied += 1
                except (ConflictError, ValidationError, NotFoundError) as exc:
                    errors.append(str(exc))
            if applied == 0:
                message = errors[0] if errors else "nothing selected"
                from agent_inbox.notify import urgent_counts
                group, _ = _group_choice(view, self.headers.get("Cookie"))
                sort, _ = _sort_choice(view, self.headers.get("Cookie"))
                projects = store.list_picker_projects(conn)
                project, _ = _project_choice({}, self.headers.get("Cookie"), projects)
                view = _scoped(view, project)
                rows, next_cursor = load_feed_page(conn, view, sort)
                self._html(409, _feed_page(
                    rows, view, message, banner=urgent_counts(conn, project),
                    counts=tab_counts(conn, project), projects=projects,
                    intents=load_feed_intents(conn, view, sort), group=group, sort=sort,
                    next_cursor=next_cursor,
                ))
                return
        self._redirect("/" + _vq(view))

    def _events(self) -> None:
        """One message when the stream is up ("refresh"), then the id of each entry that changes."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        conn = db.connect()
        try:
            # Listen before the first message: a change between the two would never reach the page.
            conn.execute(f"LISTEN {NOTIFY_CHANNEL}")
            self.wfile.write(b"data: refresh\n\n")
            self.wfile.flush()
            while True:
                for note in conn.notifies(timeout=STREAM_BEAT, stop_after=1):
                    # The id lets an entry page tell its own change from another entry's.
                    self.wfile.write(f"data: {json.loads(note.payload)['id']}\n\n".encode())
                # A comment, which the page does not hear. Without it a page closed in a quiet hour kept
                # its database connection until the next change, and enough of them left none for anyone.
                self.wfile.write(b": open\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return
        finally:
            conn.close()

    def _form(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(min(length, 1_000_000)).decode()
        # A browser sends a textarea's line breaks as CRLF.
        return {
            key: [value.replace("\r\n", "\n") for value in values]
            for key, values in parse_qs(raw, keep_blank_values=True).items()
        }

    def _wants_json(self) -> bool:
        """Asked by the React page, which reads the answer. A form post asks for a page."""
        return self.headers.get("Accept") == "application/json"

    def _bytes(
        self, status: int, payload: bytes, content_type: str, cookie: str | list[str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        for one in [cookie] if isinstance(cookie, str) else cookie or []:
            self.send_header("Set-Cookie", one)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)

    def _fail(self, status: int, message: str) -> None:
        """Why the request was refused: JSON on the JSON routes and when JSON was asked for, plain text everywhere else."""
        if self._wants_json() or urlparse(self.path).path.startswith("/api/"):
            self._json(status, {"error": message})
        else:
            self._bytes(status, _esc(message).encode(), "text/plain; charset=utf-8")

    def _json(self, status: int, payload: dict, headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _html(self, status: int, page: str, cookie: str | list[str] | None = None) -> None:
        self._bytes(status, page.encode(), "text/html; charset=utf-8", cookie)

    def _redirect(self, location: str, cookie: str | None = None) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()


def make_server(host: str = "127.0.0.1", port: int | None = None) -> ThreadingHTTPServer:
    if port is None:
        port = int(os.environ.get("INBOX_HTTP_PORT", str(HTTP_PORT)))
    return QueuedServer((host, port), InboxHandler)
