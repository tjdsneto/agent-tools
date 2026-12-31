---
name: Agent Inbox
description: A clean light inbox where AI agents ask one person questions and he answers them fast, on phone or desktop.
colors:
  bg: "#ffffff"
  ink: "#111827"
  mute: "#6b7280"
  surf: "#f3f4f6"
  line: "#e5e7eb"
  field: "#d1d5db"
  accent: "#2563eb"
  accent-press: "#1d4ed8"
  link: "#2563eb"
  on-accent: "#ffffff"
  blue-t: "#dbeafe"
  blue-i: "#1d4ed8"
  green-t: "#dcfce7"
  green-i: "#166534"
  green-d: "#16a34a"
  amber-t: "#fef3c7"
  amber-i: "#92400e"
  amber-d: "#d97706"
  red-t: "#fee2e2"
  red-i: "#991b1b"
  red-d: "#dc2626"
  grey-t: "#f3f4f6"
  grey-i: "#4b5563"
  me: "#dbeafe"
  code: "#ffffff"
  frame-bg: "#ffffff"
  bg-dark: "#111418"
  ink-dark: "#e5e7eb"
  mute-dark: "#9ca3af"
  surf-dark: "#1c2027"
  line-dark: "#2a2f37"
  field-dark: "#3d434d"
  link-dark: "#60a5fa"
  blue-t-dark: "#1e3a5f"
  blue-i-dark: "#bfdbfe"
  green-t-dark: "#14351f"
  green-i-dark: "#86efac"
  green-d-dark: "#22c55e"
  amber-t-dark: "#3a2a0a"
  amber-i-dark: "#fcd34d"
  amber-d-dark: "#f59e0b"
  red-t-dark: "#3b1414"
  red-i-dark: "#fca5a5"
  red-d-dark: "#ef4444"
  grey-t-dark: "#23272e"
  grey-i-dark: "#c3c8cf"
  me-dark: "#1e3a5f"
  code-dark: "#111418"
  av0-t: "#fde2e1"
  av0-i: "#9f1c1c"
  av1-t: "#feebc8"
  av1-i: "#8a4b08"
  av2-t: "#dcfce7"
  av2-i: "#166534"
  av3-t: "#dbeafe"
  av3-i: "#1d4ed8"
  av4-t: "#e0f2fe"
  av4-i: "#075985"
  av5-t: "#ccfbf1"
  av5-i: "#115e59"
  av6-t: "#fce7f3"
  av6-i: "#9d174d"
  av0-t-dark: "#4a1d1f"
  av0-i-dark: "#fecaca"
  av1-t-dark: "#45290d"
  av1-i-dark: "#fed7aa"
  av2-t-dark: "#14351f"
  av2-i-dark: "#bbf7d0"
  av3-t-dark: "#1e3a5f"
  av3-i-dark: "#bfdbfe"
  av4-t-dark: "#0c3448"
  av4-i-dark: "#bae6fd"
  av5-t-dark: "#0f3a36"
  av5-i-dark: "#99f6e4"
  av6-t-dark: "#46162f"
  av6-i-dark: "#fbcfe8"
typography:
  page-title:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif"
    fontSize: "22px"
    fontWeight: 650
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  page-title-wide:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif"
    fontSize: "26px"
    fontWeight: 650
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  bar-title:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif"
    fontSize: "20px"
    fontWeight: 650
    lineHeight: 1.2
  heading:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif"
    fontSize: "17px"
    fontWeight: 650
    lineHeight: 1.35
  body:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.5
  body-strong:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif"
    fontSize: "16px"
    fontWeight: 600
    lineHeight: 1.5
  secondary:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.5
  tab:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif"
    fontSize: "15px"
    fontWeight: 550
    lineHeight: 1.5
  meta:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif"
    fontSize: "13px"
    fontWeight: 600
    lineHeight: 1
  caption:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.5
  mono-id:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "13px"
    fontWeight: 400
  mono-code:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "14px"
    fontWeight: 400
rounded:
  tail: "4px"
  control: "10px"
  panel: "12px"
  chip: "13px"
  bubble: "16px"
  tab: "18px"
  toast: "20px"
  round: "50%"
spacing:
  hair: "2px"
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "20px"
  2xl: "24px"
  3xl: "48px"
  gutter: "16px"
  column: "1040px"
  bar: "56px"
  touch: "44px"
components:
  bar:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.ink}"
    typography: "{typography.bar-title}"
    height: "56px"
    padding: "0 16px"
  back-link:
    textColor: "{colors.link}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.control}"
    height: "44px"
    padding: "0 10px"
  back-link-hover:
    backgroundColor: "{colors.surf}"
  since:
    textColor: "{colors.blue-i}"
    typography: "{typography.meta}"
  tab:
    backgroundColor: "{colors.surf}"
    textColor: "{colors.ink}"
    typography: "{typography.tab}"
    rounded: "{rounded.tab}"
    height: "36px"
    padding: "0 14px"
  tab-hover:
    backgroundColor: "{colors.line}"
  tab-active:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
  chip-grey:
    backgroundColor: "{colors.grey-t}"
    textColor: "{colors.grey-i}"
    typography: "{typography.label}"
    rounded: "{rounded.chip}"
    height: "26px"
    padding: "0 10px"
  chip-green:
    backgroundColor: "{colors.green-t}"
    textColor: "{colors.green-i}"
    typography: "{typography.label}"
    rounded: "{rounded.chip}"
    height: "26px"
    padding: "0 10px"
  chip-blue:
    backgroundColor: "{colors.blue-t}"
    textColor: "{colors.blue-i}"
    typography: "{typography.label}"
    rounded: "{rounded.chip}"
    height: "26px"
    padding: "0 10px"
  chip-amber:
    backgroundColor: "{colors.amber-t}"
    textColor: "{colors.amber-i}"
    typography: "{typography.label}"
    rounded: "{rounded.chip}"
    height: "26px"
    padding: "0 10px"
  chip-red:
    backgroundColor: "{colors.red-t}"
    textColor: "{colors.red-i}"
    typography: "{typography.label}"
    rounded: "{rounded.chip}"
    height: "26px"
    padding: "0 10px"
  chip-dot:
    size: "7px"
    rounded: "{rounded.round}"
  avatar:
    backgroundColor: "{colors.av3-t}"
    textColor: "{colors.av3-i}"
    rounded: "{rounded.round}"
    size: "40px"
  avatar-sm:
    rounded: "{rounded.round}"
    size: "28px"
  list-row:
    textColor: "{colors.ink}"
    typography: "{typography.body-strong}"
    height: "72px"
    padding: "12px 16px 12px 4px"
  list-row-hover:
    backgroundColor: "{colors.surf}"
  list-row-meta:
    textColor: "{colors.mute}"
    typography: "{typography.meta}"
  unread-dot:
    backgroundColor: "{colors.accent}"
    rounded: "{rounded.round}"
    size: "8px"
  option-row:
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    height: "52px"
    padding: "8px 0"
  option-recommended:
    textColor: "{colors.blue-i}"
    typography: "{typography.meta}"
  field:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.control}"
    height: "48px"
    padding: "12px 14px"
  field-long:
    height: "112px"
  field-disabled:
    backgroundColor: "{colors.surf}"
    textColor: "{colors.mute}"
  select:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "44px"
    padding: "0 12px"
  button:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.ink}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.control}"
    height: "44px"
    padding: "0 16px"
  button-hover:
    backgroundColor: "{colors.surf}"
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.control}"
    height: "50px"
    width: "100%"
  button-primary-hover:
    backgroundColor: "{colors.accent-press}"
  button-danger:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.red-i}"
    rounded: "{rounded.control}"
    height: "44px"
    padding: "0 16px"
  notice-info:
    backgroundColor: "{colors.blue-t}"
    textColor: "{colors.blue-i}"
    rounded: "{rounded.panel}"
    padding: "12px 14px"
  notice-warn:
    backgroundColor: "{colors.amber-t}"
    textColor: "{colors.amber-i}"
    rounded: "{rounded.panel}"
    padding: "12px 14px"
  notice-error:
    backgroundColor: "{colors.red-t}"
    textColor: "{colors.red-i}"
    rounded: "{rounded.panel}"
    padding: "12px 14px"
  summary-panel:
    backgroundColor: "{colors.surf}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.panel}"
    padding: "14px 16px"
  answered-card:
    backgroundColor: "{colors.surf}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
    padding: "14px 16px"
  bubble-agent:
    backgroundColor: "{colors.surf}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.bubble}"
    padding: "8px 12px"
  bubble-me:
    backgroundColor: "{colors.me}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.bubble}"
    padding: "8px 12px"
  batch-actions:
    backgroundColor: "{colors.bg}"
    padding: "12px 16px"
  stale-toast:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.bg}"
    typography: "{typography.body}"
    rounded: "{rounded.toast}"
    padding: "10px 16px"
---

# Design System: Agent Inbox

## Overview

**Creative North Star: "The Clean Light Inbox"**

The inbox plays the category standard straight. It should read like Telegram's own screens, where its cards already land: a white ground, near-black ink, cool grey surfaces separated by hairlines, and a single blue that means "do this". Nothing in the system is themed; the craft lives in spacing, touch size, type weight and the small status signals that tell one person, at a glance, which agent asked and whether it can hear him.

Density is a phone list's density: 56px bar, 72px rows, 48-52px controls, one centred column up to 1040px wide that never grows a second column on desktop. Hierarchy comes from size and weight inside one system font family, never from boxes. Content panels (summary, answered card, notices) are filled grey or tinted surfaces with no border; lists and option rows are separated by 1px hairlines. Dark mode follows the system and keeps every role; only the values change.

The build explicitly rejects the debug-page look it replaced: bordered boxes around every block, a pipe-joined id line, and default blue underlined links standing in for navigation. It also rejects any themed or "distinctive" world; the user chose the conventional inbox on 2026-11-24.

**Key Characteristics:**
- White ground, near-black ink, one action blue.
- Pale tint plus deep ink for every status colour, in pill chips.
- One system font family; monospace only for ids and code.
- Flat: hairlines and filled surfaces, a single shadow in the whole system.
- Every control at least 44px tall.

## Colors

A cool, nearly colourless neutral set carrying one blue for action, with four status hues that only ever appear as tint-and-ink pairs. Each light token has a dark counterpart (suffix `-dark`) that follows `prefers-color-scheme: dark`; the role never changes.

### Primary
- **Action Blue** (`accent`): the primary button, the active tab, checked radios and checkboxes, the focus ring, the caret and the unread dot. It is not redefined for dark mode; it sits on the dark ground unchanged.
- **Pressed Blue** (`accent-press`): the primary button's hover fill.
- **Link Blue** (`link` / `link-dark`): links and the "Inbox" back link. Identical to Action Blue in light; brightens in dark so text links stay legible on the near-black ground.

### Status tones
Each tone is a triplet: a pale tint (`-t`) for the chip or notice background, a deep ink (`-i`) for its text, and, for green, amber and red, a stronger dot colour (`-d`).
- **Live Green** (`green-t` / `green-i` / `green-d`): Live reachability, Delivered.
- **Resumable Blue** (`blue-t` / `blue-i`): Resumable, Needs answer, Answered, Unread, waiting to deliver or delivering, and the base (info) notice. Its ink also colours the "Recommended" tag on an option.
- **Held Amber** (`amber-t` / `amber-i` / `amber-d`): Held (out of tokens, with the time it becomes answerable) and the warn notice, including the urgent-and-waiting banner on the feed.
- **Unreachable Red** (`red-t` / `red-i` / `red-d`): Unreachable, Not delivered, Urgent, the error notice and the danger button's text.
- **Quiet Grey** (`grey-t` / `grey-i`): finished states (Read, Expired, Withdrawn, Superseded, Archived) and secondary text inside the answered card and bubble timestamps.

### Project avatars
Seven fixed tint-and-ink pairs (`av0` to `av6`: rose, orange, green, blue, sky, teal, pink), each with a dark counterpart. A project's tone is the sum of its name's bytes mod 7, so the same project always gets the same colour.

### Neutral
- **Paper White** (`bg` / `bg-dark` near-black): page ground, bar, fields, secondary buttons, the batch action tray.
- **Ink** (`ink` / `ink-dark`): all primary text; also the stale toast's fill.
- **Grey Meta** (`mute` / `mute-dark`): meta lines, tab counts on unselected pills, row times, placeholders, disabled text.
- **Cool Surface** (`surf` / `surf-dark`): summary panel, answered card, agent bubble, unselected tabs, hover fills, inline code.
- **Hairline** (`line` / `line-dark`): the bar's bottom edge, row and option separators, section dividers, table cells, the frame border; also the tab hover fill.
- **Field Stroke** (`field` / `field-dark`): the 1px border of fields, selects and secondary buttons; the scrollbar thumb.
- **My Bubble** (`me` / `me-dark`): the person's own follow-up bubbles.
- **Code Inset** (`code` / `code-dark`): inline code inside the grey summary panel, so it reads against the panel instead of vanishing into it.
- **Frame White** (`frame-bg`): the sandboxed agent frame keeps a white background in both modes, because agent HTML assumes one.

### Named Rules
**The One Blue Rule.** Action Blue is the only colour that means "act". Status hues never fill a button, and no second accent exists.

**The Tint-and-Ink Rule.** A status colour always appears as a pale tint with a deep ink of the same hue. Never a saturated fill with white text, and never colour alone: every chip carries its word.

## Typography

**Body Font:** system-ui (with -apple-system, "Segoe UI", Roboto, sans-serif)
**Label/Mono Font:** ui-monospace (with SFMono-Regular, Menlo, monospace), for entry ids and code only

**Character:** The platform's own face at the platform's own sizes, so the page feels native on the phone and the Mac. Weight carries hierarchy in three steps above regular (550, 600, 650).

### Hierarchy
- **Page title** (650, 22px, 1.3, -0.01em; 26px from 760px up): the entry's question. Balanced wrapping.
- **Bar title** (650, 20px, 1.2): "Inbox" on the feed.
- **Heading** (650, 17px, 1.35): Markdown headings inside summary and detail; the answered value and the empty-state title use 17px too.
- **Body** (400, 16px, 1.5): everything readable. Text runs the full width of its column: there is no line-length cap, so a summary never stops partway across its own panel (agent-tools 0191; Tiago, 2026-12-24: "porque o resumo tem um max width no texto? … pra que?"). Only media, tables and code are held to the column (`max-width: 100%`). Row titles, legends and buttons use the 600 weight of the same size.
- **Secondary** (400, 15px): the meta lines, the answered comment. Tabs use it at 550.
- **Meta** (400, 14px): row meta, option descriptions, the frame caption; "Recommended" at 600.
- **Label** (600, 13px, line-height 1): chips. Row times use 13px regular with tabular figures.
- **Caption** (400, 12px): bubble timestamps.
- **Mono id** (13px) and **mono code** (14px): entry ids and code. An id is `<project code>-<kind><number>` (`at-q42`, `x-i3`). `x` means no registered project. Old `ib-xxxx` ids redirect to the new id. An id does not change after it is assigned.

### Named Rules
**The One Family Rule.** One system family for everything; hierarchy is size and weight. The only second face is monospace, and it is reserved for ids and code.

**The Tabular Clock Rule.** Numbers that stack or update in place (the new-since count, tab counts, feed row times, bubble times) use tabular figures so they do not jitter.

## Layout

A single centred column, 1040px wide, with a 16px gutter on every screen size; the bar's inner row shares the same width. The bar is 56px on one row from 1100px up (two rows below 1100px) and sticky at the top. The main area pads 20px top and 48px bottom. Vertical rhythm is built from 4, 8, 12, 16, 20 and 24px steps: 8px between chips and tabs, 12px under the title, 16px under the chip line, 20px between content blocks, 24px above the conversation.

The feed list bleeds to the screen edges on a phone (the 16px gutter is cancelled) and gains a top hairline and stays inside the column from 760px up. Feed rows are a grid: avatar on the left spanning, an optional about or context line above the title, title and time on top, an optional Suggested line under the title, meta below, chips below that. From 760px the chips move up beside the meta and align right. The title clamps to two lines with an ellipsis at every width, and the link (`a.row`) itself carries neither the entry id nor the engine; instead, both sit outside the link in the row footer below it (the copyable entry id first, then the session pill when present) so the row stays valid HTML without nested interactive controls. The view tabs (To answer, Updates, Runs, Done) sit centered on a single row — inside the bar's main row from 1100px up, and centered on their own row below 1100px. Below 480px the gap and padding tighten (again below 380px), so all tabs fit clear of the fade at 375px; a narrower screen scrolls them sideways under a right-edge fade rather than wrapping. `tests/test_tabs_browser.py` checks the fit, centering and hit area at 375 and 390px with 11 answerable questions and 1,319 unread reports; `tests/test_tabs_wide_browser.py` checks the single-row bar at 1100 and 1280px; `tests/test_project_bar_browser.py` checks that the project picker fits beside the title and the tools, at least 120px wide, with no tab cut off, at 375, 390, 480, 520, 560, 640, 1100 and 1280px, with a long project name and a two-digit count.

When any feed row is selected, a batch tray (Withdraw, Dismiss) appears sticky at the bottom, above the safe-area inset, with a top hairline.

### Named Rules
**The 44px Floor Rule.** Every interactive target is at least 44px tall. Where the visual is smaller (36px tabs, the 18px row checkbox), an invisible hit area makes up the difference.

**The One Column Rule.** The feed is one 1040px column at every width. Entry pages are too, up to 1099px; from 1100px they add the feed as a pane beside the entry (see Entry pane). An entry's Changes tab is the other exception: from 1100px it hides the pane until List opens it, takes up to 1600px, and holds the file tree beside the diffs, because two columns of code need the room (see Diff page). Nothing else gets a second column.

## Elevation & Depth

The system is flat. Depth comes from tonal layering (white ground, grey surface panels) and 1px hairlines, not shadows. The one shadow belongs to the stale-page toast, the only element that floats above the page.

### Shadow Vocabulary
- **Toast lift** (`box-shadow: 0 4px 16px rgba(0,0,0,.18)`): the stale-page toast only.

### Named Rules
**The Flat Inbox Rule.** Nothing at rest casts a shadow. A shadow means "this floats over the page and will go away".

## Shapes

Softly rounded rectangles for anything you type into or press (10px), slightly softer panels (12px), and true pills for chips (13px on a 26px height), tabs (18px on 36px) and the toast (20px). Avatars and dots are circles. Chat bubbles round at 16px with the corner nearest their sender pinched to 4px, the Telegram tail. Borders are 1px only: field stroke on controls, hairline on separators and the frame. Panels never carry a border.

**The Hairline-Not-Box Rule.** Lists and option rows separate with a single 1px hairline under each item; they are never wrapped in a bordered card.

## Components

### Inbox icon
A blue inbox tray with a white outline and opening, drawn on a 16 px grid so it reads on both tab themes. The source is `src/agent_inbox/icons/favicon.svg`. The same directory holds the 16 px ICO fallback and the 180 px Apple touch PNG, which adds a pale blue background for the home screen.

### Bar
- **Character:** a quiet header that names where you are and what arrived since your last visit.
- **Style:** Paper White, sticky, bottom hairline. From 1100px up, the feed, Topics and entry pages all fit on one 56px row: title (or back link) and project picker on the left, the view pills centred in the middle, and the tools on the right (on the feed and Topics, an optional `"N new since HH:MM"` status in Resumable Blue with an Action Blue dot when active entries arrived since the `ib_seen` cookie's last visit, hidden when zero or on first visit). Below 1100px the bar wraps to two rows: a 56px row with lead and tools, then the view pills centred on their own row underneath. Below 480px `"N new since HH:MM"` shortens to `"N new"` so the project picker keeps its room. The tools keep their width and the left side takes the rest, so the title and Back never wrap; a long project name ellipsizes in the picker instead. Everything that sticks below the bar (day and group headings, the entry pane and its drawer) uses its height, `--bar-h` (`57px` from 1100px up, `109px` below, and `57px` on an entry page below 760px, which has no pill row). On an entry page the tools are Filters, List, the "…" menu (when the entry can be dismissed) and Next. Below 640px the List label gives way and the tools sit 8px apart, so the project picker keeps at least 120px beside Back; on a phone (below 480px) the picker gives way too, and the list beside the entry still follows the picked project. Below 760px an entry page shows no view pills: Back returns to the view, and the bar is one 56px row.
- **"…" menu:** on an entry page, a 44px-wide, 36px pill in the bar's tools (44px hit area, `surf` fill, three dots), left of Next. It opens a popover like the Filters panel (14px radius, `pop` fill, the same soft shadow, right-aligned under the pill) with a 44px **Dismiss** item, ink text, left-aligned, Cool Surface on hover. Escape or a click outside closes it, and the page holds a live reload while it is open. E presses Dismiss whether the menu is open or not. Entries with a full-width Dismiss (unreachable or undelivered questions) and entries that cannot be dismissed have no menu.
- **Project picker:** a pill select beside the title on the feed and on entry pages: Cool Surface, ink text, 16px/600 (16px so a phone does not zoom on focus), 36px to the eye inside a 44px hit area, a grey chevron, sized to the picked name up to 220px (180px on the one-row bar from 1100px up, so the view tabs stay clear at 1100px). It holds All projects (the default), then registered projects from the agent-tools project registry (most recently active first), then a separate Unregistered group. A nested git repo under a registered umbrella counts as that umbrella. An unregistered git checkout or `.ana/` folder keeps its own option in Unregistered. Folders that are no project (`/`, scratchpads, `/tmp`, `~/projects`) share one Other option there. Two unregistered projects with one folder name show `parent/name`. No `.ana/` subfolder, project `tmp/` folder, run folder or scratchpad is its own option. While it names one project it takes the blue tint, like an active filter. A change applies at once (the Go button shows only without JS). The pick is global: the server keeps it in the `ib_project` cookie, drops it from the address with a redirect, and scopes every tab, the entry pane, Next, the tab counts, the new-since count and the urgent banner to it until All projects is picked again. A `?project=<path>` link works the same way and becomes the pick; a remembered project with no entries left is All projects. An entry from another project, opened by a link (a push, Topics, On this topic), shows as usual and keeps its highlighted place at the top of the list beside it; the rest of that list, and Next, stay in the picked project. Topics is not scoped: its outline is every project's, though its tab counts and new-since status follow the pick.
- **The View Travels Rule.** The view a page shows (tab, filters, intent) is part of every link that leaves it for an entry and back: feed rows, the pane's rows, Back, Next, Finish, the batch tray, and the redirects after answering or dismissing. Opening an entry never resets the list beside it. The project is not in those links: the picker's cookie carries it.
- **Back link:** a chevron SVG plus "Inbox" in Link Blue, 550 weight, 44px tall, 10px radius; it fills with Cool Surface on hover. The negative left margin lines the chevron up with the column edge.

### Tabs
- **Style:** pills on Cool Surface, ink text, 15px/550, 36px tall with a 44px hit area. Counts sit inline inside the pill in 13px/600 Grey Meta; on the active pill the count sits in a white rounded pill (`10px` radius) with Action Blue ink. Counts are omitted when zero.
- **State:** hover fills with Hairline grey; the current view is Action Blue with white text. Views are **To answer** (`/` — the default: open, undelivered and expired questions, carrying the count of open questions he can answer now, excluding held and unreachable), **Updates** (`/?kind=post` — unread reports, carrying its unread count), **Runs** (`/?activity=1` — run notices grouped by local day and project, with run and failure counts and expandable run links), and **Done** (`/?history=1` — answered, delivered, read and closed entries). Old `?kind=ask&state=open` links still land on **To answer**. Topics is no longer a tab; `/topics` remains reachable directly by URL.
- **Where:** in the bar's pill strip on the feed, `/topics`, and entry pages from 760px up — inline in the single bar row from 1100px up, centred on the second row below 1100px. A phone's entry page has none (see Bar). On an entry page a pill keeps him on this entry and narrows the list beside it.
- **List toolbar:** directly under the bar on every list view (`To answer`, `Updates`, `Done`), a single row of Cool Surface pill controls: **Sort** (`Needs you first`, `Newest`, `Oldest`, `Urgent first`, `Last activity`), **Group** (`None`, `Project`, `Topic`, `Intent`, `Topic tree`), and the **Filters** button on the right (icon only below 480px so Sort, Group and Filters fit on one row on a phone; icon plus `"Filters"` from 480px up). Sort and Group changes apply at once, travel in the URL across links and tab switches, and are also remembered in the `ib_sort` and `ib_group` cookies.
- **Filters:** a 36px pill button (44px hit area) with a three-line filter icon in the list toolbar on feed pages, and in the header bar on entry pages. It opens a popover panel (14px radius, `pop` fill, soft shadow, no border) holding the Type (question or report), Engine, State and Intent selects (plus Sort by on entry pages; the project is the bar's picker, not a filter here); a change applies at once (the Apply button shows only without JS), and Clear returns to the current tab while keeping Sort and Group. The filters narrow the current tab rather than replacing it. In Done, Type narrows the tab instead of switching to Updates. When a filter differs from the tab, the button takes the blue tint and an accent count badge; Group by and Sort by are views, never counted. On an entry page the panel submits to that entry, so a change narrows the pane list and stays put. Escape or a click outside closes it.
- **Sort by:** Needs you first (the default: open questions, then unread posts, then the rest; Done is newest first), Newest, Oldest, Urgent first (then newest), Last activity (most recently updated). Travels in the URL when chosen and is kept in `ib_sort`, so it holds on the feed, in the pane, and for Next.
- **Next:** on an entry page, a 36px pill in the header bar right of Filters and List ("Next" and a right chevron, `surf` fill). It opens the entry below this one in the feed, even after opening marked it read: the feed is read before the report is marked, and the answer and dismiss forms carry the next id through the post. Sending an answer or dismissing follows that link automatically (or Finish, back to the inbox, when there is no next). A follow-up stays on the entry. At the end of the feed the pill itself becomes Finish (with a check). J presses Next/Finish, K goes back to the inbox and E presses Dismiss (the "…" menu's item, or the full-width button), except while a field has focus.

### Chips
- **Style:** 26px pills, 13px/600, 10px side padding, tint background and ink text per tone.
- **Feed and pane rows:** only exceptions carry a chip: red Urgent (no dot), amber "Held until ~HH:MM" (with dot) while a held question waits, and red "Not delivered" (with dot) once an answer fails to deliver. A normal answerable row has no chip — no Needs answer, Resumable or Unreachable chip — and the feed has no "Can't deliver yet" section; the session pill under the row carries its liveness. A grouped row adds a grey "N questions" count chip.
- **Entry page:** the entry header and the On this topic / On this issue rows carry a state chip: amber Held, answerable at ~HH:MM while the question waits, and for answered or finished entries Answered once delivered, Answered while sending, Answered, held, Answered, not delivered, Unread, and grey finished states. Urgent sits before it when the entry is urgent. A normal open question has no state chip (no Live, Resumable, Needs answer or Unreachable chip); the session pill and its liveness carry that.
- **Answered:** an answered question's chip carries delivery ticks in place of the dot: one tick while sending (blue), two once the session has it (green).
- **Dot:** a 7px dot in the tone's `-d` colour precedes the label on green, amber and red chips that report a state. Blue and grey chips, and the Urgent label, carry no dot.
- **The Dot Means State Rule.** The dot marks a session's or a delivery's live state. A label that is not a state (Urgent) never gets one.

### Avatars
- **Style:** a circle with the project's initials, 40px (16px/650) in feed rows, 28px (13px) in the entry's meta line, in the project's fixed tint-and-ink pair. Two projects that share a first letter get two-letter initials ("An" for ana, "Ag" for agent-tools); a unique initial stays one letter. The initials come from the question's source project when there is one, else the asker's project (or the script when it has none). In the entry's meta line it is decorative and hidden from assistive tech, because the meta line names the project.
- **Kind badge:** on feed and pane rows, an 18px circle on the avatar's bottom-right corner, ringed 2px in the row's own fill, tells a question from a report at a glance: Action Blue with a white question mark for a question, grey ink with a white i (info) for a report. The avatar then carries `role="img"` named Question or Report.

### Feed rows
- **Style:** a 44px checkbox column, then the row: avatar, 600-weight title, right-aligned 13px time, a 14px Grey Meta line "project · You: <answer>" (the project only when a question has no source line, the answer part only once answered, like a chat preview), and the exception chips. The title wraps to at most two lines at every width, cut with an ellipsis after the second line. 72px minimum, hairline below. Inside `a.row`, neither the entry id nor the engine appears; below `a.row`, the row footer (`.row-foot`, indented to align with the title) shows the entry's id as a muted 13px monospace button with a copy icon (`at-q42`), followed by the session pill when present.
- **Entry id copy control:** a `<button type="button" class="copy-id">` outside `a.row` (and in the entry header's meta line) with a 44px invisible hit area (`::after`), muted monospace text and a small copy icon. Clicking or tapping copies the bare id (`at-q42`) without navigating or toggling the row checkbox, swaps the icon for a green check and `"Copied"` for 1.5s, and announces the copy in a polite status live region. Uses `navigator.clipboard.writeText` in secure contexts and falls back synchronously to selecting a temporary textarea (or the id span) plus `document.execCommand("copy")` on non-secure HTTP origins (such as Tailscale hostnames).
- **States:** hover fills with Cool Surface. An unread post shows an 8px Action Blue dot before the title. Order is open questions, then unread posts, then the rest. Done is newest first and grouped by day: a 13px/650 Grey Meta heading (Today, Yesterday, "Sun, Nov 22", with the year once it is not this one) that sticks below the bar, and rows under it show only the time.
- **About and context line:** when the row is a question with a source, a 12px Grey Meta line above the title shows the source's project and id, then its title, with the full label as its tooltip. Otherwise, when the entry has a topic path, the line names its last two steps, "Intent › Topic", with "… ›" in front of a longer path. One line; on a narrow row the middle name is cut with an ellipsis first and the topic keeps its room. The full path is its tooltip. Rows without a source or path have no line and keep their height.
- **Suggested line:** when an open question marks one option `recommended`, a 14px Grey Meta line between the title and the meta line reads "Suggested: <option label>", cut with an ellipsis if long.
- **Group by:** the list toolbar's Group control (None, Project, Topic, Intent, Topic tree) splits the feed into sections under 13px/650 Grey Meta headings that stick below the bar, one line each (`"Project"`, `"Topic · project"`, or `"Intent · project"`). Topic tree nests forked intents one level under their root with a 13px/600 sub-heading, indented 16px on both phone and desktop. Sections with an open question come first; `"No project"` / `"No topic"` is last. Rows inside are unchanged. The choice travels in the URL and is kept in the `ib_group` cookie, and also applies to Done, where the sections replace the day headings.
- **One row per blocker:** open questions that carry the same `blocker` key (a shared chore such as a dirty main checkout) fold into one row at the oldest one's place, in the feed, in every Group by section, and in the entry pane. The row shows the oldest question's title, a grey "N questions" chip after the exception chips, under the meta line a 13px Grey Meta line "Blocks 0080 0081 0083": what each question blocks (its ana item, else its source, else its id), each a 32px-tall Action Blue link to that question; the key is its tooltip, and in the row footer one copyable id button for every question in the cluster (wrapping cleanly). Its one checkbox selects every question in it, so Withdraw and Dismiss act on all of them. Answered or closed questions never fold.
- **Empty:** centred Grey Meta text under a 17px ink "Nothing here".

### Entry header
- **The title comes first** (agent-tools 0181, Tiago, 2026-12-24): nothing sits above it in the main column, at any width. There is no About box: it was the wrong answer to "what is this about", and it repeated what the page already says. The item an entry is about is named right under the title instead, by the first button of the links row (below), so the page never rewrites a title; telling the asker to write a title that says which item it is about is the craft rule's job (agent-tools 0182).
- Title, then the links row (below), then the meta line (small avatar plus "project · engine · time · ago"), then the session pill with its 13px Grey Meta lines under it (the session's title, project and last seen, then "Working on: <intent>"), then the topic breadcrumb when it shows, then a chip line (Urgent if any, the state chip, then "kind · id" in Grey Meta with the id as the same one-click copy control in mono, and, pushed to its right end and wrapping to its own line on a phone, the 36px secondary "Improve ▾" split button on open questions and active posts; Dismiss is in the bar's "…" menu), then the summary in a Cool Surface panel (12px radius, 14px 16px padding).
- **Working on:** the intent the session was on when it asked, from the agent registry (the "Asked from" line that used to sit above the title), shown with the session pill because it says what that session was doing. It is left out when it would repeat the session's own title or the item's title.
- **Order of an entry page:** title, links row, the meta and chip lines, the change header when there is one, the summary with its rating, the **digest** when the entry has one, the one fold “Remember the context”, the agent frame, the files nothing places, then the answer (notices, the answer form or the unreachable Dismiss) or the answered card, then the conversation and On this topic. Questions keep this order open or answered. **A report** has no answer for the background to come before, so what it shows comes first and what it folds comes last: the summary, the agent frame, the files nothing places, the digest, the one fold, then the conversation (agent-tools 0205; Tiago, 2026-12-29: "remember the context deveria estar mais abaixo na página"). Test: `tests/test_web.py` (`test_a_report_shows_its_evidence_then_its_body_and_folds_the_rest_last`). On a question at 390×844, with a long detail and nothing to look at, the first option and Send are on the first screen (`tests/test_entry_order_browser.py`). A report has no separate "Open source" line: its source is the first button of the links row.
- **Everything the answer depends on is open, above it** (agent-tools 0181, 0191): the material a choice acts on (the findings to publish, the change to approve), the pages to open before answering and every picture, clip and sound are on the page before the answer, at every width, never in a fold. Only `context` and `detail` fold. A short digest keeps the answer on the first phone screen; a long one, or a picture, pushes it down, which is the asker's trade: the clarity check (agent-tools 0182) warns, the page never refuses. Tests: `tests/test_links_digest.py`, `tests/test_links_digest_browser.py`, `tests/test_one_fold_browser.py` (390 and 1280 px).

- **A change under review** (an entry with `change`, agent-tools 0177): the order is the same, with the change header between the chip line and the summary.

- When a report has a topic path, or a question's asker named its topic path (a script or `--topic`) and the question has no source, the path shows among the meta lines under the title, after the session pill, as a 14px Grey Meta breadcrumb (root intent first, "›" between steps) that wraps on a phone. It never sits above the title.

### Links
- **Where:** right under the title, on every entry that has a source with an address or `links`, never inside a fold. The source comes first: its project · id as the label (or its title when it has neither) and its title as the note, opening the item's page (the asker's url, else an ana item's page in the ana panel). A link to that same address is not drawn again. A source with no address is a 14px Grey Meta line in the same place instead. Then the entry's `links`, in order. A row of buttons that wraps: each a bordered card (1px Hairline, 10px radius, Background fill, 9px 14px padding, 44px minimum height), growing from a 15rem basis, so three share a row on a desktop and each takes the full width on a phone. The label is 600 Action Blue text with a 15px Grey Meta "open in new tab" icon at the right end; the note, when given, sits under it in 14px Grey Meta. Each opens its page in a new tab. Hover fills Cool Surface; focus shows the 2px accent outline.

### Digest
- **Where:** under the summary, or on a report under what it shows (the frame and the files nothing places), open, never folded: Markdown rendered like the detail (headings, tables, code, artifact links), with no panel around it, so it reads as the body of the question. The Improve flow keeps the links and the digest: a rewrite that drops a link is refused, naming it, unless Tiago's feedback asks to drop that link. The feedback is read clause by clause (split at commas, full stops, "and", "but"). A clause that says to keep something, that it is fine, not to change it, "nothing", "no links" or "except" drops nothing. In any other clause, a drop word (drop, remove, cut, replace, without, "no need", "get rid of", "leave out", and their Portuguese forms) drops only what it is said of: the words right after it, or right before "is not needed", up to the first word that is not a link's name, "link", "button" or a small word like "the" or "all". Each link is matched on its own, by its address or by a word of its label next to "link" or "button" (on the word's first four letters, so "filmes" names "films"). A word two labels share names neither. Plain "links" drops them all only when it ends the clause ("remove the links") and the feedback names no link; "link" alone drops a link only when the entry has one. So "drop the films link" drops the films link and keeps the vote link, and "keep the links, cut the detail", "make the summary shorter without changing the links" and "make the links clearer" drop none. Why: a missed drop costs Tiago one more Improve with the link named, while a wrong one loses a link he never asked to lose.

### Inline media
- `![caption](artifact:<name>)` in the summary, digest, context or detail draws an attached image as the image (a tap opens the viewer), and an attached video or sound as a player with `controls`, `playsinline` and `preload="metadata"`, full width of the column (pictures and clips at most 80vh or 720px tall, contained), with the caption under it in 14px Grey Meta. A paragraph that held it splits around it, so the figure never sits inside a `<p>`. A text file or a hosted player written that way stays a link, and `[text](artifact:<name>)` stays a link as before. A file drawn inline is not drawn again anywhere on the page.
- **Media belongs to the question** (agent-tools 0191; Tiago, 2026-12-24: "as imagens/vidoes/audio/html devem fazer parte da pergunta - nao preciso de uma lista das imagens fora de contexto"). Each file shows once, where the text or the html page places it. The page keeps no second list of an entry's pictures, clips or files.
- **Files nothing places** show open right above the answer, never in the fold: a picture, clip or sound drawn as above with its file name as the caption, 18px apart; a text file as a chip that opens the viewer, the chips wrapping 8px apart. A picture, clip or sound is placed where a text field draws it (`![caption](artifact:<name>)`) or the html page has it; a link to it, or its name in a reply, shows nothing, so it does not count. A text file is a link wherever it is, so any mention places it. The text can only link a hosted player, so with no html page every one shows in the frame, whatever the text says; with a page, any mention places it, and one nothing mentions is a chip that opens it on its site. `agt inbox ask`, `post` and `update` print a warning that names each picture, clip or sound left unplaced (`media_not_placed`), and each hosted player an html page leaves out; nothing is refused.

### The one fold
- **Rule:** an entry page has at most one fold for its material, and never a fold inside a fold (agent-tools 0191; Tiago, 2026-12-24: "eu acho que nada precisa de 2 dobras na pagina"). Until then a long question had three, one of them inside another and under the answer. Menus such as Improve's and “…” are controls, not folds.
- **What is in it:** `context`, then `detail` under a Hairline, both as Markdown; links, inline media and artifact links work inside. It holds only what helps him remember or check. Nothing the answer depends on goes there, and nothing outside those two fields folds. With neither field there is no fold.
- **Name:** “Remember the context”. On a report that has a `detail` it is “Full report”, because that field is the report itself (agent-tools 0205).
- **Where:** a `<details>` (1px Hairline border, 10px radius; the summary row 600 ink, at least 44px, Cool Surface on hover, the native triangle), after the summary and the digest and above the frame and the answer. On a report it is the last block before the conversation.
- **State:** closed at every width, on questions, reports and closed entries. While it is open, a change to this entry offers the stale toast instead of reloading.

### Option rows
- **Style:** 52px rows of a 20px radio or checkbox (Action Blue when checked), the label, an optional 14px description under it, and an optional "Recommended" tag right-aligned in Resumable Blue ink at 600. Hairline between rows, none after the last.
- **Order:** the recommended option comes first, with its description as the reason; the others keep the asker's order. Other stays last.
- **Disabled:** when the session is held or unreachable the whole fieldset disables: option text and the legend turn Grey Meta, the cursor says not-allowed, and the primary button drops to 45% opacity. A warn or error notice above the form says why.
- **Other:** a choice question gets one more radio after the asker's options, inside the same fieldset, label Other, description "None of these. The comment is the reply." It is omitted when an option id is already `other`. The comment placeholder on a page that shows it is "Comment (this alone is the reply)". Sending a comment with no option selected is the same answer. A comment on one of the asker's options stays optional.

### Fields
- **Style:** 48px minimum, 12px 14px padding, 1px field stroke, 10px radius, Paper White fill, Grey Meta placeholder. Long text answers are 112px textareas resizable vertically.
- **Comment:** the answer's comment is a textarea, 72px at rest, that grows with what he types up to 60vh, then scrolls (`field-sizing: content`, with a script where the browser lacks it), so a comment of several lines is readable while he writes it (agent-tools 0191). Its line breaks show in the answered card and in the bubbles.
- **Focus:** a 2px Action Blue outline drawn inside the edge (offset -1px) and the border turns blue. Everything else focuses with a 2px Action Blue outline offset 2px.
- **Disabled:** Cool Surface fill, Grey Meta text.

### Buttons
- **Shape:** gently rounded (10px).
- **Primary:** full-width, 50px, Action Blue with white 600 text, no border; Pressed Blue on hover. "Send answer", or "Approve" beside a secondary "Revise" in a two-up pair. Below 760px they sit on a sticky tray at the bottom of the screen once the options are on it: Paper White, a top hairline, 10px 16px padding above the safe-area inset, like the batch tray (no shadow). The stale-page toast rises above the tray there.
- **Ask the agent:** under those buttons, one row of three, "More info", "Simplify" and "Ask follow up", same secondary shape, each as wide as its words ask for, on one line at 390px. Each sends a follow-up and leaves the question open. Shown only when the entry has a session or an ana agent to reach, and still tappable when the answer fieldset is disabled. A report, an answered question and an unreachable one have no answer form to sit under, so there "Ask follow up" stands alone in that place: full width on a phone, 200px or wider from 600px.
- **Ask follow up** opens a dialog like the feedback one: a textarea, Send and Cancel. A tap outside closes it, and what he typed stays. It replaced the follow-up box at the foot of the page (agent-tools 0191), which was a second place to write on a page that already has the comment; in the dialog it says what it does, leave the question open and ask.
- **Improve:** a 36px secondary split button ("Improve" + chevron) at the end of the entry's chip line on open questions and non-archived posts (hidden on answered or closed entries). Dismiss is in the bar's "…" menu; on unreachable open questions Improve sits beside the wide Dismiss below the notice. Clicking Improve sends the entry to a detached `inbox-craft` run; the chevron opens a menu with "Improve with feedback…" and "Leave feedback", each opening its dialog. While a round runs or waits on the asking session, "Improve" and "Improve with feedback…" disable, an info notice shows "Improving… (round N)", and the menu still opens for "Leave feedback". An ana agent's question gets no follow-up from Improve yet: the rewrite names the facts it is missing.
- **Leave feedback:** the dialog that saves how the entry read (did it stand on its own, what was wrong, tags) for improving the skills; it does not wake the agent. It was the Review button beside the answer's buttons until agent-tools 0191 (Tiago, 2026-12-24: "o botão review deve ser movido para dentro do dropdown do improve e ser renomeado para "leave feedback""): it is about the page, not the answer, so it sits with the other control about the page. On an entry with no Improve it is an item of the bar's "…" menu. The last feedback he saved shows under the chip line in one 14px Grey Meta line that ends in an ellipsis when it is long; the dialog has it whole.
- **Summary rating:** a thumbs up and a thumbs down ("Good summary", "Bad summary") at the end of the summary panel's last line, or on a line of their own when the text fills it: 44px targets, 19px outline icons in Grey Meta, ink on hover, the pressed one filled Action Blue (`aria-pressed`). One tap saves; the other thumb changes it; the same one again clears it. No page reload, and the agent is not told. The rating belongs to the words he read: when the summary is rewritten the thumbs start empty and the old rating keeps its text. A tap that could not be saved goes back and says so in red under the panel.
- **Dismiss:** every entry still in the feed can be dismissed. Usually it is the item in the bar's "…" menu. Under the unreachable notice it is a full-width secondary (50px, same width as Send answer) and, with Improve beside it, the only action — the answer form is omitted there (held still shows the form disabled); the same full-width button sits under the answered card when delivery failed (`undelivered`). An open question is withdrawn, so its waiter and the To answer count clear; while its session can still be reached, the menu item (and E) first asks "Withdraw this question? The agent stops waiting for an answer."; a report is archived; any other question is hidden from the feed (`delivery.dismissed`) and stays in Done. Either way the page walks to Next (or Finish). An entry already archived, withdrawn, superseded or dismissed shows no Dismiss.
- **Secondary:** 44px, Paper White with the field stroke, 600 ink text, Cool Surface on hover.
- **Danger:** the secondary button with Unreachable Red ink (Withdraw).
- **Press:** every button nudges down 1px while pressed, except under reduced motion.
- **Disabled:** 45% opacity, not-allowed cursor, no press nudge.

### Notices
- **Style:** 12px radius, 12px 14px padding, tint background with ink text. Warn is amber (held session, urgent-and-waiting banner); error is red (unreachable session; a failed action, with `role="alert"`). Info is blue: the shared-blocker notice below, and `Improving… (round N)` while a crafter round is in flight. A link inside inherits the notice ink at 600.
- **Shared blocker:** on an open question whose blocker other open questions share, a blue notice above the answer form says "N other questions wait on the same blocker (`key`). Your answer goes to all N+1." and lists them oldest first as the feed row does, as underlined links in the notice's ink. Sending answers every one of them with the same value and comment; one whose options cannot take that answer stays open.

### Answered card
- **Character:** the receipt that closes the loop.
- **Style:** a Cool Surface panel: a 14px "Your answer" heading in Quiet Grey ink, the chosen value at 17px, the optional comment in 15px grey, then the delivery mark and "From Telegram · 06:20". The mark is a single tick with "Sent, waiting to deliver" (or "Delivering to the session") in Quiet Grey 600, two ticks with "Delivered to the session" in Live Green ink, an amber chip with a dot when the session held delivery (followed by a warn notice saying why and to reply in chat), or a red chip with a dot when not delivered.
- **Landing:** when a sent answer becomes delivered while the page is open, the second tick draws in (420ms, ease-out) and the card fades from Live Green tint back to Cool Surface (1.4s). The page remembers the last mark it showed per entry in sessionStorage, so a plain reload never replays it. Off under reduced motion.

### Conversation bubbles
- **Style:** up to 85% wide, 8px 12px padding, 16px radius with a 4px tail corner. The agent's replies sit left on Cool Surface; the person's follow-ups sit right on My Bubble blue. A 12px tabular timestamp sits right-aligned under the text, Quiet Grey ink for the agent, Resumable Blue ink for the person. The person's bubbles end with delivery ticks after the time: one while the follow-up waits, two once the session has it (its seq is at or below the entry's delivered_seq).

### On this topic
- Closes the entry page when other entries share its topic, after the conversation: a 16px heading, then up to 10 rows, newest first, each a 48px link with the title (550, one line, ellipsis) on the left and the state chip plus a 13px Grey Meta age on the right. Hairline between rows, none after the last; hover underlines the title.

### Topic outline
- **Where:** `/topics`, reachable directly by URL (no longer a tab in the bar). One row per intent, read live from the agent registry on each load. Read-only apart from links.
- **Intent row:** a `<details>` summary, 56px minimum: an 18px Grey Meta chevron that turns down when open, the 600-weight title (two lines, then an ellipsis), the age right-aligned in 13px tabular Grey Meta, a 14px Grey Meta line "project · engine · counts" (counts like "2 open topics · 1 question waiting"), and chips: the owning session's state (green Live with its dot, grey Idle, Ended or Unknown), or amber "Not picked up" for a fork no session adopted, plus a blue "N to answer" when questions wait. A hairline separates intents; on a phone the list bleeds to the screen edges like the feed.
- **Topic row:** the same grid at 48px, with a 550-weight title and its status chip (blue Open, grey Done, grey Parked). It has no meta line.
- **Order:** intents with a question waiting or a fork not picked up come first, then those with open topics, then the rest, each most recent activity first. Finished intents (nothing waiting, no open or parked topic, no live session) are left out behind a secondary "Show finished (N)" button at the end, which becomes "Hide finished" once they are shown. Shown, they come last and start closed. The `ib_finished` cookie keeps the choice.
- **Open by default:** intents that aren't finished, and topics with something waiting under them.
- **Inside:** an intent first lists its sessions: engine, short mono id, state chip and, for a session that isn't live and whose engine has a resume command, a 13px mono command on Cool Surface (with `cd <dir> &&` in front when the directory is known) that scrolls inside itself. Then come its timeline and its children. A timeline is a 2px Hairline rail, 44px in from the row's edge, of 14px lines ("Label text via …") with a 13px clock on the right. Lines about an inbox entry are 44px links whose text is Link Blue. A topic's timeline also lists each fork opened from it.
- **Nesting:** each level indents 16px, up to three levels. Deeper levels keep the third level's indent and put a 13px/600 Grey Meta "↳ N" before the title.
- **Live reload:** the page reloads on store changes like the feed until a branch is opened or closed; after that it offers the stale toast instead.

### Delivery ticks
- **Character:** Telegram's grammar for "it reached them".
- **Style:** a drawn SVG, 17x16 (15x14 in bubbles), 1.8px round stroke in the surrounding ink. One check means sent; two overlapping checks mean the session has it. Labelled "Sent" or "Delivered" for assistive tech. Never an emoji or a text glyph.

### Entry pane
- **Where:** entry pages from 1100px. The bar's inner row widens to 1240px; under it, a 380px pane holds the feed rows and the entry fills the rest (24px 40px padding, 760px max).
- **Style:** the pane is sticky under the bar, scrolls on its own, and has a right hairline. It holds only the list: the view pills and filters that narrow it are in the bar. Its rows are feed rows without the checkbox, chips under the meta, and include the same row footer with the copyable entry id. The current entry's row is marked `aria-current` with a Hairline grey fill, neutral so every chip tone stays readable on it. Batch actions stay on the feed.

### Agent frame
- A full-width sandboxed iframe, 280px minimum, hairline border, 12px radius, always white inside, open above the answer on every entry, for an html page or, with none, for the hosted players. The line under it, in 14px Grey Meta, is there only while the question can be answered: "Answer below.", or how a click in the picture picks an option. It never says "Reference only": what is in the frame is part of the question. `"picture": "asked"` (agent-tools 0181) is still accepted and changes nothing.
- **Its own origin:** the frame is sandboxed with `allow-scripts allow-popups allow-same-origin`, on the iframe and in the frame page's CSP, so it runs with the frame origin (`:8445`, `:8798`, `frame.home`, `inbox-frame.localhost`), never the inbox page's. Claude's browser pane loads only what a page on this machine (`127.0.0.1`, `localhost`) asks for: it blocks every request from a frame without an origin, and every request from a page on the tailnet host. So the frame has an origin, and a page opened on this machine gets its frame from this machine (`http://127.0.0.1:8798`, or a configured local frame origin); a page opened at `inbox.home` gets `frame.home`, and one opened at its loopback twin `inbox.localhost` gets `inbox-frame.localhost` (`INBOX_FRAME_LOCALHOST_ORIGIN`); a page opened anywhere else gets the configured one. The pane also blocks `*.home`, since those names resolve to the tailnet address, so in the pane open `inbox.localhost` or `127.0.0.1:8797`. The agent's script still cannot reach the inbox page, its DOM or its forms. It can read other entries' frame pages and attachments, and the host's cookies that are not HttpOnly (cookies ignore ports; the inbox keeps only view preferences there). Being the same site as the page, it usually shares the page's browser process, where a frame without an origin had one of its own. A frame origin that is one of the page's own keeps the frame without an origin, because scripts with the page's origin could lift the sandbox.
- The frame reports its content height to the entry page; the iframe grows to fit, so only the page scrolls — never an inner scrollbar on the picture. The height follows the window: a resize or a phone rotation re-measures it.
- **A new screen inside the picture opens at its top.** A page with several screens sends `parent.postMessage({ inbox: "top" }, "*")` when it shows another one, and the entry page scrolls the frame's top to 12px under the header. iPhone Safari ignores `scrollIntoView()` from a framed page on another origin, so a page that only calls that opens each screen at its end there. The message is heard only from the entry's own frame. Test: `tests/test_frame_top_browser.py`.
- **Files the page places with `{{artifact:NAME}}`** sit in a card inside the frame, so a screenshot of a web page never reads as more of the inbox: 8px padding, a 1px Field-stroke border, 12px radius, a Surface fill, 16px between cards, and a caption under the picture with the file name in 600 13px monospace on the left and its size in Grey Meta on the right. Dark mode uses the dark field stroke and surface. A file the agent's HTML places itself (`src="artifact:NAME"`) gets no card.
- **Opening an image:** a click or tap opens it in the entry's viewer, wider for an image (up to 1400px). It opens fitted to the dialog when that keeps it at least half its own width, and at its own size otherwise (a desktop screenshot on a phone), where it scrolls; a tap switches, and "Open in new tab" gives the file itself. A cmd- or ctrl-click opens the new tab directly.
- **A silent frame:** when the frame reports no height within 5 seconds, one line above the caption says "The picture did not load.", with a link to the picture's own page and every file the frame shows as a link. It hides again if the frame reports later.

### Change header
- **Where:** on an entry with `change`, under the chip line and before the summary. A bordered panel (Hairline border, 12px radius, 12px 14px padding, 8px between lines).
- **Lines:** the item as a link, "0150 · title", with "· filed 2026-12-15" in Grey Meta; `branch → base` in mono; the worktree path in mono with a 44px secondary "Open in Cursor" button (a `cursor://file/<path>` link; `INBOX_IDE=vscode` makes it "Open in VS Code"); "2 commits · 2 files · +A −R" in 14px Grey Meta with the counts in Green and Red ink. The Changes tab, not a button here, leads to the diff. A worktree folder that is gone shows its path and "(removed)", with no button.
- **Counted from:** the commit the branch left its target from, stored with the change as `fork` when the entry is made. So the commits and the diff stay the same after the branch is merged. An entry made before `fork` existed counts from the target as it is now; when its head is already in the target, from where the target stood before the merge that brought it in (that merge's first parent).
- **Deleted target:** a target that was another item's branch is deleted when that item ships. The header then names the repository's default branch as the target, and an entry with no `fork` counts from it, by the same rules.
- **Gone:** when the head commit is no longer in the repository (or neither the target, a default branch nor the `fork` is), the counts and the button give way to one amber notice: "The commit abc1234 is no longer in agent-tools, so the diff can't be shown." Never an empty diff.

### Entry tabs
- **Where:** on an entry with a change, under the chip line and above everything else: three tabs, Entry (`/e/<id>`), Commits (`/e/<id>/commits`) and Changes (`/e/<id>/change`, and `?commit=`), like a pull request's Conversation, Commits and Files changed. An entry without a change has none.
- **Style:** an underline row on a Hairline: each tab 15px 550 in Grey Meta, 44px tall, 12px side padding; the current one in Ink with a 2px Action Blue underline and `aria-current="page"`; hover turns the text Ink. Commits carries the commit count and Changes the changed-file count, each in a Cool Surface pill (13px 600, tabular figures), while the change can be read. Underlined so they read apart from the bar's view pills.
- **One page:** the tabs are the same entry page: the bar with the view pills, the project picker, Filters, List and Next; the title, meta and chip line; the pane. Only what is under the tabs changes. The Entry tab holds the change header and the entry's own material; the Commits tab holds the commit list below; the Changes tab holds the diff page below. The tabs, the Commits tab's rows, every link on Changes (Previous and Next commit, All changes, Unified and Split, Files) and its answer form keep the list's view (`?kind=`, `?group=` and the rest), so the pane and Next stay in the list it was opened from.
- **The pane on Changes:** from 1100px the Changes tab starts with the pane hidden, so the diff has the width; List opens it, and the Changes tab remembers that apart from the Entry tab (`inbox-pane-changes` in local storage). Below 1100px the pane is the drawer, as on the Entry tab.
- **No reload under a reader:** a change to this entry on the Changes tab always shows the stale-page toast; it never reloads the diff by itself.

### Commits tab
- **Where:** the entry's Commits tab, under the tabs. The pane stays beside it as on the Entry tab.
- **List:** a heading, "N commits on `branch` since `base`", then a bordered list of the change's commits newest first. Each row is one 44px link to that commit's diff on the Changes tab: the short hash in mono Grey Meta, the subject in Ink 550, and on the right in Grey Meta the commit's own size (`+added −removed · N files`, measured as its diff is shown) and how long ago. The row wraps on a phone, with the size under the subject. Hover gives the row a Cool Surface fill.
- **Empty and gone:** a branch with no commits says "No commits on this branch."; a change whose commits are gone shows the change header with its notice, as the other tabs do.

### Diff page
- **Where:** the entry's Changes tab, under the tabs. It shows all the changes on the branch at once. `?commit=<hash>`, reached from the Commits tab, shows that commit's own diff, against the commit before it; a hash that is not one of the change's commits is a 404.
- **Stepping between commits:** on a commit's diff, a row above the heading: "All changes" in Link blue with a left chevron, where the commit sits ("Commit 2 of 5" in Grey Meta, the first commit on the branch is 1), then Previous commit and Next commit as 44px buttons with chevrons. At an end, the button with no commit stays in place, unavailable (`aria-disabled`, Grey Meta at half strength).
- **Files:** "N files changed" lists each file with its added and removed counts, linking to its diff. Each file's diff is a bordered `<details>` (open, unless the diff has more than 3,000 changed lines) whose 44px Cool Surface summary holds the path in mono ("old → new" for a rename, "(added)" or "(deleted)" in Grey Meta) and the counts.
- **Lines:** a 13px mono table: old number, new number, then a sign column with `−` or `+` as text, then the line. Removed lines are Red tint, added lines Green tint; inside a removed line and the added line that replaced it, the changed words are `<del>` and `<ins>` with a stronger tint of the same hue. Code keeps its spacing and scrolls sideways inside its own block; prose (`.md`, `.markdown`, `.txt`, `.rst`), written one paragraph to a line, wraps, so a changed sentence reads in place on a phone. The page itself never scrolls sideways at 390 or 1280. A run of more than 8 unchanged lines keeps 3 lines next to each change and folds the rest behind a full-width "Show N unchanged lines" bar in Link blue that opens it in place. A binary file says "Binary file, not shown".
- **Layout switch:** from 900px, the "All changes on …" (or "Commit …") heading shares its row with the tools, right-aligned: the Files button, then a Unified / Split pill pair on a Cool Surface track (20px radius, 2px padding). Each pill is 15px 600 text in a 36px pill whose hit area reaches 44px; the current one is an Action Blue fill with white text and `aria-current`. The links are `?view=unified` and `?view=split`, which keep `?commit=`; the choice is kept in the `ib_diff_view` cookie, so a reload, another entry and a later visit open the same way. Below 900px there is no switch and every diff is unified, whatever the cookie says.
- **Split:** each file's diff becomes a two-sided table, old on the left and new on the right, each side with its number, sign and text (number columns 52px, sign 20px, the two text columns sharing the rest; a 1px Hairline between the halves). Unchanged lines show on both sides. A run of removed lines faces the added lines that follow it, one to one; where one side has more lines, the other side's cells are Cool Surface, empty. Removed and added cells keep the Red and Green tints and the word marks. Both sides wrap, code included, so nothing scrolls sideways. Folds, hunk headers and the full-width bars span both sides. The unified table stays in the page under the split one, so crossing 900px (a rotated tablet) swaps them without a reload.
- **File tree:** from 1100px, a 260px column left of the diffs, sticky under the bar, with its own scroll and a Hairline on its right. "N files" in Grey Meta 600, then the changed files nested by folder in the diff's order: a folder is a `<details>` (open) with a rotating chevron and its name in Grey Meta mono; a folder that holds only one folder is one row (`src/agent_inbox`). A file row is its name in 13px mono (ellipsised; the full path in its title), "(added)" or "(deleted)" in Grey Meta, and its Green/Red counts at 12px; it links to the file's diff. Rows are 32px tall, 44px on a coarse pointer, 8px radius, Cool Surface on hover. The file whose diff is at the top of the screen is marked with a Resumable Blue fill and `aria-current="location"`, and the tree scrolls to keep it in view. While the tree shows, the flat "N files changed" list is hidden; below 1100px, or with the tree closed, the list shows instead.
- **Files button:** from 1100px, left of the pills: a 36px Cool Surface pill (44px hit area) with a panel icon and "Files", Resumable Blue while the tree is open. It shows or hides the tree in place (`aria-expanded`, `aria-controls="ftree"`) and keeps the choice in the `ib_diff_files` cookie; without script it is a link to `?files=closed` or `?files=open`.
- **Line comments** (open questions only): each line number is a button. A tap selects that line and opens a comment box under it; a second tap on the same file and side, or a shift-click, makes it a range. The box is a card pinned to the visible width (Popover fill, hairline, 10px radius) with the range in mono, a textarea and Save comment / Cancel. A saved comment shows as the same card under its last line, with Edit and Delete (in Split, the card sits under that line on its own side, with the other side left empty, and the same comment shows across the unified table), and in the list above the answer buttons as `path:start–end` links. A comment written on All changes stays on that view; a comment written on one commit, including the latest, stays on that commit's page. Drafts are kept by the inbox, so a reload or another device shows them. A report, or a closed question, shows the diff with plain numbers and no comment controls.
- **Answer:** the approve control under the diff and on the entry, its second button "Request changes". With at least one line comment it needs no note: the comments are the reason. The answer carries `comments` (path, side, start, end, commit, text).

### Stale-page toast
- **Character:** the signature interaction. The feed reloads itself on every store change. An entry page reloads itself only when its own entry changes, unless the person has typed into any field, played a clip in the text or used the frame (a press, a key, or a clip that plays in it); then it offers the reload instead of wiping the answer or starting a paused video again.
- **Another entry's change:** never reloads an entry page and never shows the toast, because that page did not change. The list beside it, Next, the tab counts, the shared-blocker notice and "On this topic" are refreshed in place; one that holds the keyboard focus waits for the next change.
- **What still catches up under the toast:** the conversation, and a newer html page in the frame, unless he has used the frame: then the toast's Reload brings the newer page.
- **Style:** fixed, centred 20px above the bottom, an Ink pill (20px radius, 10px 16px padding) with Paper White text, the Toast lift shadow, and an underlined 650 "Reload" link. Announced as a status.

## The React version

An entry's page is React since 2026-12-31. The feed, Runs, Topics and the Commits and Changes tabs are still the pages that `web.py` writes, and share their header, rows and answer form with the text above. React follows that text too, except for what is here, which Tiago chose on 2026-12-30 by voting on each change. When the last page that needs a part of the text above has moved, its part of this section replaces it.

### Every page

- **Grey Meta** is `#5b6270` in light, not `#6b7280`, which reads at 3.9:1 on the open row and 4.4:1 on a grey panel. Dark is unchanged.
- **A row's parts keep one order:** the title and the date; where it stands (a chip, then "Suggested: …" or "You: …"); where it came from (project and item, session chip, id). A part with nothing to say is left out, and the others keep their order. The second line is as tall with words as with a chip, so rows whose titles take the same lines are the same height.
- **On a phone, and in the list beside an entry** (a row up to 480px wide) the title takes the whole width. The project and the session chip share a line, and the id and the date the one after it, so an ordinary project and agent are read whole at 320px. When both names are long, each is cut. The item is not shown there; it is in the chip's tooltip.
- **Session chip:** who asked, 24px tall, in three parts: how it was running, its name, and the logo of its harness. It is the only place that names an agent or a script, so the name is not repeated beside it. Someone's chat has no name in it.
  - **How it was running** has one drawing each: a person when someone was in the chat, the same person struck through when nobody was, and a robot for a run the ana daemon started. Nothing is drawn when the Inbox does not know. Someone's chat is never named Autopilot, whatever name the entry was sent with (Tiago, 2026-12-31).
  - **The logos** are in their brands' colours, the same in light and in dark (Tiago, 2026-12-31). Those colours belong to the logos and are not in the palette. Cursor's has none, so it is Ink. Hermes's own logo is a portrait that cannot be read this small, so it has a blue wing (Tiago, 2026-12-31), `#0000f0` in light and `#6b74ff` in dark, where the first cannot be seen. Any other harness has two stars in Ink, the usual sign for AI, and is named in the tooltip.
  - **All of them together** (each way of running, each harness with its logo, name and id, and their chips) are in Storybook, under Icons, Who Asked. A harness added to `harnessNames.ts` shows there by itself, and the story fails until it has a logo.
  - **The words** for both icons are its accessible name and its tooltip: "shipper, Autopilot, Antigravity". The item, the session's title and its task come after them.
  - **A long name** is cut with an ellipsis, and the icons stay.
  - It opens the session in the Agent Registry. A script has no session, so its chip is not a link.
- **Can't be answered:** the row steps back: regular grey title, grey avatar, no suggestion. It has no chip (Tiago, 2026-12-30, once he had seen it with one); a screen reader hears "Can't be answered" before the title.
- **Kind badge:** only in a list that mixes questions and reports. A speech bubble for a question, a page for a report.
- **The open row** has a 3px blue bar on its left edge as well as the grey.

### An entry's page

- **Header:** the copyable id stands in front of the title, outside the heading, so a screen reader hears only what is asked. Under it, one line: small avatar, project, the title of the session when it is someone's chat, session chip, then the date and age, with Improve at its end. On a phone it takes two. The priority shows only when it is not normal, and what became of the entry only when it ended with no answer (Withdrawn, Superseded, Expired, Archived). The session's title, its task and when it was last seen are in the chip's tooltip, not on the page. A long project name is cut with an ellipsis before anything leaves the screen.
- **Under the header,** in this order: the panel of a question that can't be answered any more, the links row, the topic breadcrumb, the last feedback he saved, then what Improve is doing.
- **From one entry to the next** the page stays and only the entry changes: the list keeps its place and the bar does not blink. The new entry starts at its top, with the focus on its title. Back returns to the entry before, where he had left it. What he typed and did not send stays with its entry, in the form and in each dialog, until he sends it or leaves the page.
- **After an answer or a Dismiss** it goes to the next entry, or to the feed after the last one. Next skips the questions that the same answer went to.
- **Filters and the project** are picked on the page: the panel stays open, the list changes beside the entry, and Back does not go through each pick. The open entry stays in the list whatever narrows it.
- **The list:** a column from 1100px, whose edge can be dragged, or moved with the arrow keys. Below that it is a drawer over the page, which takes the focus to the open row, gives it back when it closes, and closes when he picks an entry.
- **A change to this entry** shows at once, with no reload. When he has typed, opened the fold, played a clip or used the frame, the stale-page toast offers it instead. What he does himself never brings up the toast.
- **When something does not work,** the page says so where he did it, and why. The entry that was there stays when a refresh fails.
- **More info, Simplify and Ask follow up** are 44px, under the form. A report, and a question already answered, have Ask follow up alone.
- **The "…" menu** is on every entry that has something to put in it: Dismiss, unless it is on the page, and Leave feedback, when there is no Improve.
- **Recommended** is a blue tint-and-ink tag right after the option's words.
- **Comment** has a visible label, and says when it is optional. Its field's edge is dark enough to see (3:1); Field Stroke is not.
- **A question answered in words** has one field, the answer. It has no comment under it: a second field asks him to split what he has to say.
- **Approve and Revise** are side by side at every width, Approve in Action Blue. The comment comes first, because Revise needs it.
- **What is missing** is said in red right under the field that needs it, and the focus goes to that field.
- **While an answer is on its way,** the button he pressed says so and nothing can be changed. When it does not get there, a red notice over the button says why, and what he picked and typed stays.
- **The answered card** says the answer in the words of the options (what he wrote, when it was Other), then where it is: one tick when the Inbox has it, two green ticks when the session has it, an amber chip when the session holds it, a red one when it was not delivered. For the last two it says what to do, and the buttons are inside the card.
- **Send again** gives the same answer to the session once more. It is the first action of an answer that was not delivered, with Dismiss next to it.
- **A question that can't be answered any more** has a grey panel in the place of the form, with Dismiss inside. It is not red: nothing failed, and there is nothing to fix.

## Do's and Don'ts

### Do:
- **Do** use Action Blue for every action and selection, and for nothing else.
- **Do** pair every status hue as tint plus ink, with its word in the chip; add the dot only for a reported state.
- **Do** give each project its fixed avatar tone from the byte-sum rule, so the same project is always the same colour.
- **Do** keep every control at least 44px tall, extending small visuals with an invisible hit area.
- **Do** separate list items with a 1px hairline and group content in filled Cool Surface panels at 12px radius.
- **Do** decide every new colour token's dark value (or, like Action Blue, decide it stays), keeping its role.

### Don't:
- **Don't** wrap blocks in bordered boxes, join ids and meta with pipes, or use default blue underlined links as navigation; that is the debug-page look this build replaced.
- **Don't** introduce a themed world, a display face or a second accent colour.
- **Don't** add shadows to anything that rests on the page; the toast is the only floating element.
- **Don't** fill a chip or button with a saturated status colour and white text.
- **Don't** reload the page over a half-typed answer or a video he played or paused; offer the reload toast instead.
