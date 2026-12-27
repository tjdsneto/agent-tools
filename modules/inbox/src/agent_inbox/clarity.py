"""Shared clarity checks for inbox entries and the draft checker."""
from __future__ import annotations

import re

LIMITS = {
    "title_characters": 80,
    "title_missing_question_mark": 0,
    "title_leading_id": 0,
    "title_project_prefix": 0,
    "title_earlier_answer": 0,
    "summary_words": 70,  # two or three sentences that introduce the topic
    "context_missing": 0,  # no context layer, or one under CONTEXT_MIN_WORDS words
    "mechanism_hits": 0,  # field dumps, branch/worktree paths, config keys as content
    "options_restated": 0,  # detail re-lists control option ids (radios already show them)
    "visual_without_picture": 0,  # UI or design proposal with no html and no --attached
    "unexplained_jargon": 0,  # tracked terms with no gloss right after them
    "file_pointer_only": 0,  # detail points at tmp/file instead of holding the judged text
    "prose_compare_missing_arms": 0,  # style/prose A/B without the arms on the page
    "judged_list_without_page": 0,  # a list of labelled items to judge, and no html page that shows each one
}

LEADING_ID = re.compile(
    r"^(?:(?:close|ship)\s+)?(?:issue\s+)?(?:#?\d{4}|#\d+|(?:ib|tp)-[a-z0-9]+)\b",
    re.I,
)
PROJECT_SLUG = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)+", re.I)
EARLIER_ANSWER = re.compile(
    r"""\b(?:as discussed|after\s+(?:"[^"]+"|'[^']+'|“[^”]+”|‘[^’]+’))""",
    re.I,
)


# Patterns that usually mean the agent pasted its scratchpad, not the decision material.
MECHANISM = [
    re.compile(r"\bfrontmatter\b", re.I),
    re.compile(r"\breviewVerdict\b"),
    re.compile(r"\bshipMode\b"),
    re.compile(r"\bapprovedBy\b"),
    re.compile(r"\bworktree\s+\.\./"),
    re.compile(r"\bbranch\s+[\w._/-]+/[\w._/-]+"),
    re.compile(r"\bstate\s+review\b", re.I),
    re.compile(r"\bNo approved\b"),
]

# True visual judgment surfaces — not the words "Visual Explainer" or "visual ask".
VISUAL_NOISE = re.compile(
    r"visual\s+explainer|visual\s+asks?|not\s+a\s+diagram|diagram-first",
    re.I,
)
VISUAL = re.compile(
    r"\b(banner|layout|mockup|mock-?up|screenshot|side[- ]by[- ]side|"
    r"wireframe|hero|icon\s+grid|icon\s+pick|before/?after)\b",
    re.I,
)

# Explicit design-change signals: a proposal phrase next to a table, schema,
# service, flow or ownership, or a before/after pair of sentences. Mentioning an
# existing service or table is not a proposal. This is a self-check for the
# crafter's draft; a phrasing outside these signals is the crafter's judgment.
DESIGN_SUBJECT = r"(?:table|schema|service|flow|workflow)"
DESIGN_CHANGE = re.compile(
    r"\b(?:add(?:ing)?|introduc(?:e|ing)|creat(?:e|ing))\s+(?:[\w-]+\s+){0,5}"
    rf"{DESIGN_SUBJECT}\b"
    r"|\b(?:approv(?:e|ing)|recommend(?:ing)?|propos(?:e|ing)|us(?:e|ing))\s+"
    r"(?:[\w-]+\s+){0,3}(?:new|separate|additive)\s+(?:[\w-]+\s+){0,4}"
    rf"{DESIGN_SUBJECT}\b"
    r"|\b(?:change|changing)\s+(?:who\s+owns|ownership\s+of)\b"
    r"|\b(?:move|moving|transfer|transferring|shift|shifting)\s+(?:[\w-]+\s+){0,5}ownership\b"
    r"|\b(?:take|taking)\s+over\s+(?:[\w-]+\s+){1,5}from\s+\w+",
    re.I,
)
# "Today X. Under the proposal Y." — the after sentence may follow one more sentence.
BEFORE_AFTER = re.compile(
    r"(?:^|[.?!]\s+)(?:today|currently|right\s+now)\b[^.?!]*[.?!]\s+"
    r"(?:[^.?!]*[.?!]\s+)?"
    r"(?:under\s+(?:the|this|my|our)\s+proposal|with\s+(?:the|this)\s+change|"
    r"after\s+(?:the|this)\s+change)\b",
    re.I,
)
NEGATED_PROPOSAL = re.compile(
    r"\b(?:not|never|no\s+need\s+to|without|avoid(?:ing)?|\w+n['’]t)"
    r"\s+(?:(?:need\s+to|plan\s+to|intend\s+to|have\s+to|want\s+to|be)\s+)?$",
    re.I,
)

JARGON = (
    r"disposable\s+postgres(?:ql)?",
    r"worker\s+slots?",
    r"additive\s+migrations?",
)
# A gloss right after the term: a parenthesis, a colon or dash, or an
# is/means/which-is clause. The cold read still decides if it explains well.
GLOSS = re.compile(
    r"[`\"'”’]?\s*(?:\((?P<aside>[^)]*)\)"
    r"|(?::|[—–])\s*\w+\s+\w+"
    r"|,?\s*(?:(?:which|that)\s+(?:is|are|means?)|is|are|means?|meaning|i\.e\.,?)\s+\w+\s+\w+)",
    re.I,
)
# A parenthesis that says when or how often, not what the term is.
ASIDE_TIMING_START = re.compile(
    r"^\s*(?:\d|(?:on|at|in|during|before|after|since|until|last|next|this|yesterday|"
    r"today|tomorrow|earlier|recently)\b)",
    re.I,
)
ASIDE_FREQUENCY = re.compile(
    r"\b(?:once|twice|thrice|again|already|times?|ago|daily|weekly|monthly|every)\b",
    re.I,
)


FILE_POINTER = re.compile(
    r"(?:\bhttps?://[^\s)`>]+)|"
    r"(?P<local>(?<![\w/:~])(?:"
    r"(?m:^[ \t]*Item:[ \t]*`?(?!https?://)[^\s`]*[/.][^\s`]+`?)|"
    r"`(?:~/|/|\.?/?tmp/)[^\n`]+`|"
    r"(?:~/|/(?!/)|\.?/?tmp/)[\w./-]+)|"
    r"\bsee\s+(?:the\s+)?(?:tmp|file|doc|draft)\b|"
    r"\bpoints?\s+at\s+`?[\w./-]+\.(?:md|txt|html)`?|"
    r"\bfull\s+(?:text|draft|compare)\s+in\s+`?[\w./-]+)",
    re.I,
)


PROSE_COMPARE = re.compile(
    r"\b("
    r"style\s+policy|reply\s+style|prose\s+style|compare\s+(?:the\s+)?(?:four|styles|arms|answers|wordings)|"
    r"which\s+(?:style|wording|arm)|A/?B(?:/?C(?:/?D)?)?\s+(?:style|prose|compare|test)|"
    r"four\s+(?:arms|answers|styles|wordings)|quatro\s+(?:respostas|versões)"
    r")\b",
    re.I,
)
ARM_HEADING = re.compile(
    r"^(?:#{1,6}[ \t]+|\*\*)?[ \t]*(?:arm[ \t]+)?"
    r"(?P<label>[A-D]|Option[ \t]+[1-4])"
    r"(?=[ \t]*[:.)—–-]|[ \t]*\*\*|[ \t]*$)",
    re.I,
)
ARM_MIN_WORDS = 40

CONTEXT_MIN_WORDS = 30
_CONTEXT_LABELS = (
    r"(?:context|contexto|background|remember\s+the\s+context|relembrar\s+o\s+contexto)"
)
CONTEXT_ATX_HEADING = re.compile(
    rf"^\s*(?P<hashes>#{{1,6}})\s+{_CONTEXT_LABELS}\s*:?(?:\s+#+\s*)?$",
    re.I,
)
CONTEXT_BOLD_HEADING = re.compile(
    rf"^\s*\*\*\s*{_CONTEXT_LABELS}\s*:?\s*\*\*\s*:?\s*$",
    re.I,
)
ATX_HEADING = re.compile(r"^\s*(?P<hashes>#{1,6})\s+\S")
BOLD_HEADING = re.compile(r"^\s*\*\*[^*]+\*\*\s*$")
CODE_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")

# A line that opens with an item's label: "**M01** · film · 10.3 s", "- F3: ...", "### B2".
JUDGED_ITEM = re.compile(r"(?m)^\s*(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+)?(?:\*\*|`)?(?P<label>[A-Z]{1,3}\d{1,3})\b")
JUDGED_LIST_MIN = 3

OPTIONS_HEADING = re.compile(r"(?m)^\s*Options?\s*:\s*$")
OPTION_LINE = re.compile(r"(?m)^\s*[-*+]\s*`?([a-z][\w-]*)`?\s*[\(:]")


def words(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


def mechanism_hits(text: str) -> int:
    return sum(1 for p in MECHANISM if p.search(text or ""))


def options_restated(detail: str, control: dict | None) -> int:
    """1 when detail re-lists the control's option ids; else 0."""
    if not detail or not control:
        return 0
    opts = control.get("options") or []
    ids = {o.get("id") for o in opts if isinstance(o, dict) and o.get("id")}
    if len(ids) < 2:
        return 0
    if OPTIONS_HEADING.search(detail):
        return 1
    listed = {m.group(1) for m in OPTION_LINE.finditer(detail)}
    if len(ids & listed) >= 2:
        return 1
    return 0


def context_layer(entry: dict) -> str:
    """The entry's context layer: its `context` field, else a context section opening `detail`."""
    field = entry.get("context")
    if isinstance(field, str) and field.strip():
        return field
    lines = entry_text(entry, "detail").splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        return ""

    first = lines[0]
    atx_match = CONTEXT_ATX_HEADING.match(first)
    if atx_match:
        open_level: int | None = len(atx_match.group("hashes"))
    elif CONTEXT_BOLD_HEADING.match(first):
        open_level = None
    else:
        return ""

    body = []
    fence_char = ""
    fence_len = 0
    for line in lines[1:]:
        fence_match = CODE_FENCE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if not fence_char:
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and line.strip() == marker:
                fence_char = ""
                fence_len = 0
            body.append(line)
            continue

        if not fence_char:
            heading_match = ATX_HEADING.match(line)
            if heading_match:
                level = len(heading_match.group("hashes"))
                if open_level is None or level <= open_level:
                    break
            elif open_level is None and BOLD_HEADING.match(line):
                break

        body.append(line)
    return "\n".join(body)


def context_missing(entry: dict) -> int:
    """1 when the entry has no context layer, or one too thin to reintroduce the topic."""
    return 1 if words(context_layer(entry)) < CONTEXT_MIN_WORDS else 0


def proposes_design_change(text: str) -> bool:
    if BEFORE_AFTER.search(text):
        return True
    return any(
        not NEGATED_PROPOSAL.search(text[:match.start()])
        for match in DESIGN_CHANGE.finditer(text)
    )


def looks_visual(title: str, summary: str, detail: str) -> bool:
    blob = " ".join([title or "", summary or "", detail or ""])
    cleaned = VISUAL_NOISE.sub(" ", blob)
    return bool(VISUAL.search(cleaned)) or any(
        proposes_design_change(text or "") for text in (title, summary, detail)
    )


def glossed(text: str, end: int) -> bool:
    match = GLOSS.match(text, end)
    if not match:
        return False
    aside = match.group("aside")
    if aside is None:
        return True
    return (
        words(aside) >= 2
        and not ASIDE_TIMING_START.search(aside)
        and not ASIDE_FREQUENCY.search(aside)
    )


def unexplained_jargon(text: str) -> int:
    """Count tracked terms that never appear with a gloss right after them."""
    hits = 0
    for phrase in JARGON:
        found = list(re.finditer(rf"\b{phrase}\b", text, re.I))
        if found and not any(glossed(text, match.end()) for match in found):
            hits += 1
    return hits


def has_picture(entry: dict, attached: bool) -> bool:
    if attached:
        return True
    html = entry.get("html")
    if isinstance(html, str) and html.strip():
        return True
    return False


def has_file_pointer(detail: str) -> bool:
    return any(match.group("local") for match in FILE_POINTER.finditer(detail))


def file_pointer_only(detail: str) -> int:
    """1 when little is left to read after removing local file references."""
    if not has_file_pointer(detail):
        return 0
    stripped = FILE_POINTER.sub(lambda match: " " if match.group("local") else match[0], detail)
    return int(words(stripped) < 40)


def compare_arms(detail: str) -> dict[str, list[str]]:
    arms = {}
    body = None
    for line in detail.splitlines():
        match = ARM_HEADING.match(line)
        if match:
            label = " ".join(match["label"].upper().split())
            body = arms.setdefault(label, [])
            # Bold labels can have the reply on the same line after the closing stars.
            if line.lstrip().startswith("**"):
                _, _, inline = line[match.end():].partition("**")
                body.append(inline.strip().lstrip(":").strip())
        elif ATX_HEADING.match(line) or BOLD_HEADING.match(line):
            body = None
        elif body is not None:
            body.append(line)
    return arms


def prose_compare_missing_arms(title: str, summary: str, detail: str) -> int:
    # Detail can describe rules for comparisons without asking for one.
    if not PROSE_COMPARE.search(f"{title}\n{summary}"):
        return 0
    arms = compare_arms(detail)
    if len(arms) < 2:
        return 1
    return int(
        has_file_pointer(detail)
        and all(words(" ".join(body)) < ARM_MIN_WORDS for body in arms.values())
    )


def judged_list_without_page(entry: dict) -> int:
    """1 when a question lists labelled items to judge and has no page that shows each one."""
    if has_picture(entry, attached=False):
        return 0
    text = f"{entry_text(entry, 'summary')}\n{entry_text(entry, 'detail')}"
    labels = {match["label"] for match in JUDGED_ITEM.finditer(text)}
    return int(len(labels) >= JUDGED_LIST_MIN)


def entry_text(entry: dict, key: str) -> str:
    value = entry.get(key)
    return value if isinstance(value, str) else ""


def title_measures(title: str, project: str) -> dict[str, int]:
    title = title.strip()
    prefix, colon, _ = title.partition(":")
    prefix = prefix.rstrip()
    project_prefix = bool(colon and prefix) and (
        prefix.casefold() == project.casefold() or bool(PROJECT_SLUG.fullmatch(prefix))
    )
    return {
        "title_characters": len(title),
        "title_missing_question_mark": int(not title.endswith("?")),
        "title_leading_id": int(bool(LEADING_ID.match(title))),
        "title_project_prefix": int(project_prefix),
        "title_earlier_answer": int(bool(EARLIER_ANSWER.search(title))),
    }


def measure(
    entry: dict, attached: bool = False, text_attached: bool = False, *, question: bool = False,
) -> dict:
    title = entry_text(entry, "title")
    summary = entry_text(entry, "summary")
    detail = entry_text(entry, "detail")
    control = entry.get("control")
    body = f"{summary}\n{detail}"
    visual_gap = 0
    if looks_visual(title, summary, detail) and not has_picture(entry, attached):
        visual_gap = 1
    return {
        **(title_measures(title, entry_text(entry, "project")) if question else {}),
        "summary_words": words(summary),
        "context_missing": context_missing(entry),
        "mechanism_hits": mechanism_hits(body),
        "options_restated": options_restated(detail, control if isinstance(control, dict) else None),
        "visual_without_picture": visual_gap,
        "unexplained_jargon": unexplained_jargon(
            "\n".join((title, summary, context_layer(entry), detail))
        ),
        "file_pointer_only": 0 if text_attached else file_pointer_only(detail),
        "prose_compare_missing_arms": prose_compare_missing_arms(title, summary, detail),
        **({"judged_list_without_page": judged_list_without_page(entry)} if question else {}),
    }
