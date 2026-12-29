from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

import psycopg

from agent_inbox import clarity, reach, store, topics
from agent_inbox.errors import ConflictError, ValidationError
from agent_inbox.validate import LINK_LABEL_MAX, LINK_NOTE_MAX, MAX_LINKS

MAX_ANA_DOC_CHARS = 6_000
MAX_HISTORY_ITEMS = 8
MAX_HISTORY_CHARS = 2_000
MAX_RESULT_CHARS = 14 * 1024 * 1024
STARTUP_GRACE_SECONDS = 30.0
CRAFTER_TIMEOUT_SECONDS = 5 * 60
REPLY_TIMEOUT_SECONDS = 24 * 60 * 60
_SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")

# Crafter processes this serve started. Same zombie-reaping reason as dispatch._children.
_children: dict[int, tuple[subprocess.Popen, str]] = {}


def pid_alive(pid: int) -> bool:
    launch = _children.get(pid)
    if launch is not None:
        child, _ = launch
        if child.poll() is None:
            return True
        _children.pop(pid, None)
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def improvable(entry: dict) -> bool:
    """Open questions and non-archived posts can be sent to the crafter."""
    return (entry["kind"] == "ask" and entry["state"] == "open") or (
        entry["kind"] == "post" and entry["state"] != "archived"
    )


def is_ana_ask(entry: dict) -> bool:
    """Whether the entry was written by an ana agent (``--agent``, or ``ANA_AGENT`` in its run)."""
    return bool((entry.get("asker") or {}).get("agent"))


def can_ask_original(entry: dict) -> bool:
    """Whether Improve may send the original asking session a follow-up.

    Only a registry session the inbox has not marked unreachable qualifies. An ana
    agent's question is treated as unreachable: Improve sends it no follow-up and the
    rewrite states the facts it is missing (Tiago, 2026-12-14; the ana follow-up is 0148).
    """
    if (entry.get("delivery") or {}).get("reachability") == "unreachable":
        return False
    if is_ana_ask(entry):
        return False
    return bool((entry.get("asker") or {}).get("session_id"))


def _find_ana_root(asker: dict) -> Path | None:
    candidates: list[Path] = []
    for raw in (asker.get("cwd"), asker.get("project")):
        if not raw:
            continue
        p = Path(raw)
        candidates.append(p)
        try:
            out = subprocess.run(
                ["git", "-C", str(p), "rev-parse", "--git-common-dir"],
                capture_output=True, text=True, timeout=2, stdin=subprocess.DEVNULL,
            )
            if out.returncode == 0 and out.stdout.strip():
                common = Path(out.stdout.strip())
                if not common.is_absolute():
                    common = (p / common).resolve()
                candidates.append(common.parent)
        except (OSError, subprocess.TimeoutExpired):
            pass
    agent_proj = asker.get("agent_project")
    if isinstance(agent_proj, str) and _SAFE_ID.fullmatch(agent_proj):
        candidates.append(Path.home() / "projects" / agent_proj)
    for cand in candidates:
        if (cand / ".ana").is_dir():
            return cand
    return None


def _read_bounded(path: Path, limit: int = MAX_ANA_DOC_CHARS) -> str:
    try:
        with path.open(encoding="utf-8", errors="replace") as source:
            text = source.read(limit + 1)
    except OSError:
        return ""
    if len(text) > limit:
        return text[:limit] + "\n… [truncated]"
    return text


def recover_context(entry: dict) -> dict[str, Any]:
    """Read-only context recovery from the registry or ana item/run."""
    asker = entry.get("asker") or {}
    session_id = asker.get("session_id")
    engine = asker.get("engine")
    ctx: dict[str, Any] = {
        "session": None,
        "topic_context": None,
        "ana_item_path": None,
        "ana_item": "",
        "ana_run_report_path": None,
        "ana_run_report": "",
    }
    if session_id:
        try:
            ctx["session"] = reach.resolve(session_id)
        except Exception:
            ctx["session"] = None
        resolved_engine = (ctx["session"] or {}).get("agent_type") or engine
        if resolved_engine:
            path = topics.path_for(engine=resolved_engine, session_id=session_id, topic=None)
            if path:
                ctx["topic_context"] = " › ".join(node["title"] for node in path if node.get("title"))
    item = asker.get("item")
    run = asker.get("run")
    if item or run:
        ana_root = _find_ana_root(asker)
        if ana_root is not None:
            if isinstance(item, str) and _SAFE_ID.fullmatch(item):
                for pattern in (
                    f".ana/issues/{item}-*.md",
                    f".ana/issues/{item}.md",
                    f".ana/issues/closed/{item}-*.md",
                    f".ana/issues/closed/{item}.md",
                ):
                    matches = sorted(
                        path for path in ana_root.glob(pattern)
                        if path.is_file() and path.resolve().is_relative_to(ana_root.resolve() / ".ana" / "issues")
                    )
                    if matches:
                        ctx["ana_item_path"] = str(matches[0])
                        ctx["ana_item"] = _read_bounded(matches[0])
                        break
            if isinstance(run, str) and _SAFE_ID.fullmatch(run):
                run_dir = ana_root / ".ana" / "runs" / run
                report = run_dir / "report.md"
                if report.is_file() and report.resolve() == ana_root.resolve() / ".ana" / "runs" / run / "report.md":
                    ctx["ana_run_report_path"] = str(report)
                    ctx["ana_run_report"] = _read_bounded(report)
    return ctx


_CRAFT_SKILL = Path(__file__).resolve().parents[4] / "skills" / "inbox" / "inbox-craft" / "SKILL.md"


def _improve_guidance() -> str:
    skill = _CRAFT_SKILL.read_text(encoding="utf-8")
    section = re.search(r"^## Improve mode[ \t]*\n(.*?)(?=^#{1,2}[ \t]|\Z)", skill, re.MULTILINE | re.DOTALL)
    if not section or not section[1].strip():
        raise OSError("inbox-craft has no Improve mode guidance")
    return section[1].strip()


def build_brief(entry: dict, round_num: int, feedback: str | None, context: dict[str, Any]) -> str:
    """Build the self-contained improve brief for the detached crafter run."""
    eid = entry["id"]
    prior_rounds = (entry.get("improve") or {}).get("rounds") or []
    reply_seq = prior_rounds[-1].get("reply_seq") if prior_rounds else None
    can_ask = can_ask_original(entry) and not reply_seq

    lines: list[str] = [
        f"You are running inbox-craft in IMPROVE MODE for inbox entry `{eid}` ({entry['kind']}).",
        "",
        "## Inbox-craft guidance",
        _improve_guidance(),
        "",
        f"## Improve round: {round_num}",
    ]
    if feedback:
        lines.extend(["", f"## Tiago's feedback (takes precedence over defaults)", feedback[:MAX_ANA_DOC_CHARS]])

    lines.extend([
        "",
        "## Current entry",
        f"- id: {eid}",
        f"- kind: {entry['kind']}",
        f"- state: {entry['state']}",
        f"- priority: {entry.get('priority')}",
        f"- title: {(entry.get('title') or '')[:MAX_ANA_DOC_CHARS]}",
        f"- summary: {(entry.get('summary') or '')[:MAX_ANA_DOC_CHARS]}",
        "",
        "### Current links (the pages Tiago opens to answer)",
        json.dumps(entry.get("links") or [], indent=2)[:MAX_HISTORY_CHARS * 2],
        "",
        "### Current digest (the material the options act on, shown above the answer)",
        (entry.get("digest") or "(empty)")[:16_000],
        "",
        "### Current context",
        (entry.get("context") or "(empty)")[:16_000],
        "",
        "### Current detail",
        (entry.get("detail") or "(empty)")[:16_000],
    ])
    if entry.get("html"):
        html_text = entry["html"]
        if len(html_text) > 8_000:
            html_text = html_text[:8_000] + "\n<!-- truncated -->"
        lines.extend(["", "### Current html", html_text])
    if entry.get("control") is not None:
        lines.extend([
            "",
            "### Current control (READ-ONLY: NEVER modify options or control)",
            json.dumps(entry["control"], indent=2)[:8_000],
        ])
    if entry.get("topic_path"):
        lines.extend(["", "### Topic path", json.dumps(entry["topic_path"])[:MAX_HISTORY_CHARS]])
    if entry.get("artifacts"):
        lines.extend(["", "### Stored artifacts", json.dumps(entry["artifacts"])[:MAX_HISTORY_CHARS]])
    if entry.get("review"):
        lines.extend(["", "### Previous review note", json.dumps(entry["review"])[:MAX_HISTORY_CHARS]])

    thread = entry.get("thread") or []
    lines.extend(["", "## Thread (follow-ups and replies)"])
    if thread:
        recent = thread[-MAX_HISTORY_ITEMS:]
        if reply_seq and all(ev.get("seq") != reply_seq for ev in recent):
            recent = [ev for ev in thread if ev.get("seq") == reply_seq] + recent
        for ev in recent:
            lines.append(f"- [{ev.get('seq')}] {ev.get('type')} ({ev.get('via')}, {ev.get('at')}): {(ev.get('text') or '')[:MAX_HISTORY_CHARS]}")
    else:
        lines.append("(no messages yet)")

    revisions = entry.get("revisions") or []
    updates = entry.get("updates") or []
    if revisions or updates or len(prior_rounds) > 1:
        lines.extend(["", "## Revisions and prior rounds"])
        for rev in revisions[-MAX_HISTORY_ITEMS:]:
            lines.append(f"- revise [{rev.get('seq')}]: {json.dumps(rev.get('old'))[:MAX_HISTORY_CHARS]}")
        for upd in updates[-MAX_HISTORY_ITEMS:]:
            old = {key: value for key, value in (upd.get("old") or {}).items() if key != "html"}
            lines.append(f"- update [{upd.get('seq')}]: {json.dumps(old)[:MAX_HISTORY_CHARS]}")
        for prior in prior_rounds[:-1][-MAX_HISTORY_ITEMS:]:
            lines.append(f"- improve round {prior.get('round')}: {(prior.get('feedback') or '')[:MAX_HISTORY_CHARS]}")

    lines.extend(["", "## Recovered context (read-only)"])
    if context.get("topic_context"):
        lines.append(f"- topic context: {context['topic_context'][:MAX_ANA_DOC_CHARS]}")
    if context.get("session"):
        session = context["session"]
        for key in ("agent_type", "title", "summary"):
            if session.get(key):
                lines.append(f"- session {key}: {str(session[key])[:MAX_HISTORY_CHARS]}")
    if context.get("ana_item_path"):
        lines.extend(["", f"### Ana item ({context['ana_item_path']})", context.get("ana_item") or ""])
    if context.get("ana_run_report_path"):
        lines.extend(["", f"### Ana run report ({context['ana_run_report_path']})", context.get("ana_run_report") or ""])

    lines.extend([
        "",
        "## Rules and allowed actions",
        '- Return one JSON object: {"update": {"title": "...", "summary": "...", "digest": "...", "links": [...], '
        '"context": "...", "detail": "...", "html": "..."}}.',
        "- The inbox validates and applies the update to this entry. Only title, summary, digest, links, "
        "context, detail, and html are accepted.",
        f'- `links` is at most {MAX_LINKS} {{"label", "url", "note"}} objects (label up to {LINK_LABEL_MAX} characters, '
        f'note up to {LINK_NOTE_MAX}, url HTTP(S)). Sending `links` replaces the list: keep every current link unless '
        "Tiago's feedback asks to drop it, or the rewrite is refused.",
        "- The page shows `summary`, `digest` and `html` open, above the answer. `context` and `detail` share one closed fold "
        'above it, "Remember the context": what the answer depends on is never only there. A report has no answer: '
        'it shows `html`, then `digest`, and the fold comes last, called "Full report" when it holds a `detail`.',
        "- A stored artifact shows where the text or the html puts it (`![caption](artifact:NAME)`, `src=\"artifact:NAME\"`). "
        "Put each one next to what it is about, once.",
        "- Put the background a reader who remembers nothing needs in `context`. Do not open `detail` with a `## Context` heading.",
        # The crafter cannot run check-ask-clarity, so the brief carries the limits it measures.
        f"- Keep the title to {clarity.LIMITS['title_characters']} characters or fewer, one line ending in `?` for a question, "
        f"and the summary to {clarity.LIMITS['summary_words']} words or fewer.",
    ])
    if can_ask:
        lines.append(
            'Follow-up is available this attempt. If critical facts are missing, return {"followup": "the exact missing facts to ask for"} '
            "instead. The inbox asks the original author once and resumes when they reply."
        )
    else:
        lines.append(
            "Follow-up is unavailable this attempt. Return a rewrite using the available facts "
            "and state any unfillable gap plainly."
        )
        if is_ana_ask(entry) and not reply_seq:
            lines.append(
                "The author is an ana agent, which Improve cannot ask. Name each fact the rewrite "
                "is missing on the page, so Tiago sees what is unknown."
            )
    return "\n".join(lines) + "\n"


def _claude_bin() -> str:
    configured = os.environ.get("AGENT_INBOX_CLAUDE") or "claude"
    found = shutil.which(configured)
    if found:
        return str(Path(found).absolute())
    if configured == "claude":
        nvm = Path(os.environ.get("NVM_DIR") or Path.home() / ".nvm")
        candidates = {}
        for binary in (nvm / "versions" / "node").glob("v*/bin/claude"):
            version = binary.parent.parent.name[1:].split(".")
            if len(version) == 3 and all(part.isdecimal() for part in version) and shutil.which(binary):
                candidates[tuple(map(int, version))] = binary
        if candidates:
            return str(candidates[max(candidates)].absolute())
    raise FileNotFoundError(f"Cannot find {configured!r}. Install Claude Code or set AGENT_INBOX_CLAUDE.")


def crafter_argv() -> list[str]:
    return [
        _claude_bin(), "-p", "--output-format", "json", "--permission-mode", "dontAsk",
        "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
        "--no-session-persistence", "--system-prompt",
        "Rewrite the selected inbox entry from the supplied brief. Return only the requested JSON object.",
    ]


def start_crafter(entry_id: str, round_num: int, brief: str) -> dict[str, Any]:
    """Detach the model with a bounded brief on stdin and no tools."""
    argv = crafter_argv()
    directory = Path(tempfile.mkdtemp(prefix=f"inbox-improve-{entry_id}-"))
    out = directory / "result"
    env = {key: os.environ[key] for key in ("HOME", "PATH", "TMPDIR", "USER", "LANG") if key in os.environ}
    # Keep the bin directory of the launcher (even if it is a symlink) so an
    # npm-installed Claude can use the Node runtime installed alongside it.
    env["PATH"] = os.pathsep.join((str(Path(argv[0]).parent), env.get("PATH") or os.defpath))
    env["CLAUDE_CODE_SESSION_ATTENDED"] = "0"
    try:
        with tempfile.TemporaryFile(mode="w+b") as prompt, out.open("wb") as output:
            prompt.write(brief.encode())
            prompt.seek(0)
            proc = subprocess.Popen(
                argv, stdin=prompt, stdout=output, stderr=subprocess.DEVNULL,
                start_new_session=True, cwd=directory, env=env,
            )
    except OSError:
        shutil.rmtree(directory)
        raise
    result_path = str(out)
    _children[proc.pid] = (proc, result_path)
    return {"round": round_num, "pid": proc.pid, "out": result_path, "directory": str(directory)}


def _cleanup(inflight: dict) -> None:
    for key in ("msg", "out", "err"):
        if inflight.get(key):
            Path(inflight[key]).unlink(missing_ok=True)
    if inflight.get("directory"):
        shutil.rmtree(inflight["directory"], ignore_errors=True)


def _read_result(inflight: dict) -> dict:
    try:
        with Path(inflight["out"]).open(encoding="utf-8") as source:
            raw = source.read(MAX_RESULT_CHARS + 1)
        if len(raw) <= MAX_RESULT_CHARS:
            envelope = json.loads(raw)
            if isinstance(envelope, dict) and not envelope.get("is_error"):
                result = envelope.get("result")
                if isinstance(result, str):
                    result = result.strip()
                    if result.startswith("```json\n") and result.endswith("```"):
                        result = result.removeprefix("```json\n").removesuffix("```")
                    parsed = json.loads(result)
                    if isinstance(parsed, dict):
                        return parsed
    except (KeyError, OSError, ValueError, TypeError):
        pass
    return {}


def _events_after(conn: psycopg.Connection, entry_id: str, seq: int) -> list[dict]:
    return conn.execute(
        "SELECT seq, type, body FROM events WHERE entry_id = %s AND seq > %s ORDER BY seq",
        (entry_id, seq),
    ).fetchall()


def _expired(raw: str | None, seconds: float) -> bool:
    if not isinstance(raw, str) or not raw:
        return True
    try:
        started = datetime.fromisoformat(raw)
    except ValueError:
        return True
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - started).total_seconds() >= seconds


def _discard_inflight(inflight: dict) -> None:
    # A persisted PID can belong to a different process after the server restarts.
    pid = inflight.get("pid")
    launch = _children.get(pid)
    if launch is not None and launch[1] == inflight.get("out"):
        child, _ = _children.pop(pid)
        try:
            child.kill()
            child.wait(timeout=0.1)
        except (OSError, subprocess.TimeoutExpired):
            pass
    _cleanup(inflight)


def _followup_failure_reason(delivery: dict) -> str:
    results = delivery.get("results") or []
    last = results[-1] if results else None
    if isinstance(last, dict):
        if last.get("error"):
            return f"follow-up delivery failed: {last['error']}"
        if last.get("reason"):
            return f"follow-up delivery {last.get('result') or 'failed'}: {last['reason']}"
        if last.get("result"):
            return f"follow-up delivery {last['result']}"
    return "follow-up could not be delivered to the asking session"


def _finish(conn, entry_id: str, imp: dict, status: str, error: str | None = None) -> str:
    cur = imp["rounds"][-1]
    imp.pop("inflight", None)
    imp.pop("starting", None)
    imp["status"] = cur["status"] = status
    if error:
        cur["error"] = error
    store.save_improve(conn, entry_id, imp)
    return status


def _entry_changed(events: list[dict]) -> bool:
    return any(
        event["type"] == "revise" or (event["type"] == "update" and (event["body"] or {}).get("fields"))
        for event in events
    )


_WORD = re.compile(r"[^\W_]+")
# Words and phrases that ask to take out what follows them, in English and Portuguese.
_DROP_WORDS = frozenset(
    "drop remove delete cut omit lose without replace swap "
    "tira tirar tire remova remover apaga apague apagar sem exclui exclua excluir corta corte cortar "
    "troca troque trocar substitui substitua".split()
)
_DROP_BEFORE = (
    ("no", "need"), ("dont", "need"), ("don", "t", "need"), ("do", "not", "need"), ("get", "rid"), ("take", "out"),
    ("leave", "out"), ("leave", "off"), ("leaving", "out"), ("n\u00e3o", "precisa"), ("nao", "precisa"), ("de", "fora"),
)
# Phrases that ask to take out what comes before them ("the films link is not needed").
_DROP_AFTER = (
    ("not", "needed"), ("no", "longer", "needed"), ("unnecessary",), ("can", "go"), ("desnecess\u00e1rio",),
    ("desnecess\u00e1rios",), ("desnecess\u00e1ria",), ("desnecess\u00e1rias",), ("pode", "sair"), ("podem", "sair"),
)
_VERB_BEFORE_AFTER = frozenset("is are seems seem looks look \u00e9 s\u00e3o est\u00e1 est\u00e3o".split())
# A clause that says to keep something, that it is fine, or not to change it drops nothing, even with a drop
# word in it ("without changing the links"), nor one that says "nothing" or "no links". Nor does one with
# "except", which this rule cannot read.
_KEEP = re.compile(
    r"\b(?:keep|keeps|keeping|kept|preserve|preserving|retain|retaining|unchanged|untouched|intact|stay|stays"
    r"|except|nothing|none|mant[e\u00e9]m|manter|mantenha|mantenham|mantid[oa]s?|intact[oa]s?|exceto|menos|salvo"
    r"|nada|nenhum|nenhuma)\b|\bno (?:links?|buttons?)\b"
    r"|\bleav(?:e|es|ing)\b(?! (?:out|off)\b)|\bdeix(?:a|e|ar|em|am)\b(?! de fora\b)"
    r"|\bwithout(?: [^\W_]+){0,3} [^\W_]+ing\b|\bsem [^\W_]+(?:ar|er|ir)\b|\bas (?:it is|they are|is)\b"
    r"|\bcomo est[\u00e3a]o\b"
    r"|\b(?:is|are|looks?|seems?|est[\u00e3a]o|est[\u00e1a]|ficam?|t[\u00e1a])"
    r" (?:[^\W_]+ )?(?:fine|good|ok|okay|right|great|bons|bom|boas|boa|certos?|[\u00f3o]timos?)\b"
    r"|\b(?:don['\u2019]?t|do not|never|no need to|n[\u00e3a]o|nunca) (?:[^\W_]+ ){0,2}"
    r"(?:change|touch|alter|edit|drop|remove|cut|delete|lose|replace|swap|mud|mex|tir|remov|cort|apag|toc|troc)"
)
_CLAUSE = re.compile(r"[,;:!?\n()]|\.(?=\s|$)|\b(?:and|but|then|also|plus|e|mas|depois|tamb[\u00e9e]m)\b")
_LINK_NOUNS = frozenset("link links button buttons bot\u00e3o bot\u00f5es botao botoes url urls address".split())
# Words that may sit around a link's name between the drop word and the end of what it drops.
_FILL = frozenset(
    "the a an all every each both any these those this that of for from in on please too entirely completely "
    "altogether now one ones question entry page ask o os as um uma uns umas do dos da das nos na nas todo "
    "toda todos todas cada esse esses essa essas este estes esta estas por favor inteiro pergunta pedido "
    "p\u00e1gina pagina".split()
)
_EVERY = frozenset("all every each todo todos cada".split())
_LABEL_STOP = frozenset("link links page pages open here this that with from your into about more view".split())


def _phrase_at(words: list[str], i: int, phrases) -> int:
    """The length of the phrase that starts at words[i], or 0."""
    for phrase in phrases:
        if tuple(words[i:i + len(phrase)]) == phrase:
            return len(phrase)
    return 0


def drops_asked(feedback: str, links: list[dict]) -> set[str]:
    """The addresses of the entry's links that Tiago's feedback asks to drop.

    The feedback is read clause by clause, split at commas, full stops and words like "and" and "but". A
    clause that says to keep something, that it is fine, or not to change it drops nothing. In any other
    clause a drop word (drop, remove, cut, replace, without, "no need", in English or Portuguese) drops the
    links it is said of: the words right after it (or right before "is not needed"), up to the first word that
    is not a link's name, "link", "button", or a small word like "the" or "all". A link is named by its
    address or by a word of its label (matched on its first four letters, so "filmes" names "films"), next to
    "link" or "button"; a word two labels share names neither. Plain "links" drops them all, and "link" the
    only one, when it ends the clause and the whole feedback names no link. A piece that only names a link
    ("and the vote link") belongs to the clause before it."""
    text = re.sub(r"[ \t]+", " ", feedback.casefold()).replace("\u2019", "'")
    for i, link in enumerate(links):
        url = link["url"].strip().casefold()
        for form in (url, url.split("://", 1)[-1]):
            if form:
                text = text.replace(form, f" linkurl{i} ")
    stems = [
        {word[:4] for word in _WORD.findall(link["label"].casefold()) if len(word) >= 4 and word not in _LABEL_STOP}
        for link in links
    ]

    def names(words) -> set[int]:
        found = {i for i in range(len(links)) if f"linkurl{i}" in words}
        for word in words:
            hits = [i for i, own in enumerate(stems) if len(word) >= 4 and word[:4] in own]
            if len(hits) == 1:
                found.add(hits[0])
        return found

    def part_of_mention(word: str) -> bool:
        return word in _FILL or word in _LINK_NOUNS or word.startswith("linkurl") or bool(names([word]))

    names_any = bool(names(_WORD.findall(text)))
    dropped: set[int] = set()

    def drop(run: list[str], whole: bool) -> None:
        if any(word in _LINK_NOUNS or word.startswith("linkurl") for word in run):
            dropped.update(names(run))
        every = "links" in run or ("link" in run and (len(links) == 1 or bool(set(run) & _EVERY)))
        if whole and every and not names_any:
            dropped.update(range(len(links)))

    clauses: list[str] = []
    for piece in _CLAUSE.split(text):
        words = _WORD.findall(piece or "")
        if not words:
            continue
        if clauses and all(part_of_mention(word) for word in words):
            clauses[-1] += " " + piece
        else:
            clauses.append(piece)
    for clause in clauses:
        if _KEEP.search(clause):
            continue
        words = _WORD.findall(clause)
        for i, word in enumerate(words):
            size = 1 if word in _DROP_WORDS else _phrase_at(words, i, _DROP_BEFORE)
            if size:
                j = i + size
                while j < len(words) and part_of_mention(words[j]):
                    j += 1
                drop(words[i + size:j], whole=j == len(words))
            if _phrase_at(words, i, _DROP_AFTER):
                k = i
                while k > 0 and words[k - 1] in _VERB_BEFORE_AFTER:
                    k -= 1
                start = k
                while start > 0 and part_of_mention(words[start - 1]):
                    start -= 1
                drop(words[start:k], whole=start == 0)
    return {links[i]["url"] for i in dropped}


def dropped_links(row: dict, update: Any, feedback: str | None) -> list[dict]:
    """The entry's links a rewrite leaves out that Tiago's feedback did not ask to drop.

    A rewrite with no `links` keeps them all, so only a rewrite that sends `links` can drop one."""
    if not isinstance(update, dict) or "links" not in update:
        return []
    kept = {
        link.get("url") for link in update.get("links") or [] if isinstance(link, dict) and isinstance(link.get("url"), str)
    }
    kept = {url.strip() for url in kept}
    links = row.get("links") or []
    asked = drops_asked(feedback, links) if feedback else set()
    return [link for link in links if link["url"] not in kept and link["url"] not in asked]


def _apply_result(conn, entry_id: str, row: dict, imp: dict, cur: dict, result: dict) -> str:
    if not improvable(row):
        return _finish(conn, entry_id, imp, "failed", f"entry became {row['state']}")
    if _entry_changed(_events_after(conn, entry_id, int(cur.get("start_seq") or 0))):
        return _finish(conn, entry_id, imp, "failed", "entry changed during the rewrite. Try Improve again.")
    if set(result) == {"update"}:
        dropped = dropped_links(row, result["update"], cur.get("feedback"))
        if dropped:
            names = ", ".join(f'"{link["label"]}"' for link in dropped)
            return _finish(
                conn, entry_id, imp, "failed",
                f"crafter dropped the link {names}; Improve keeps every link unless your feedback asks to drop it",
            )
        try:
            update = store.update_entry(conn, entry_id, result["update"])
        except ValidationError:
            return _finish(conn, entry_id, imp, "failed", "crafter returned an invalid rewrite")
        cur["update_seq"] = update["seq"]
        cur["completed_at"] = store._now_iso()
        return _finish(conn, entry_id, imp, "done")
    text = result.get("followup")
    if set(result) == {"followup"} and isinstance(text, str) and text.strip() and not cur.get("reply_seq"):
        if not imp["inflight"].get("allow_followup", True) or not can_ask_original(store.get_entry(conn, entry_id)):
            return _finish(conn, entry_id, imp, "failed", "crafter requested facts from an unavailable author")
        token = uuid.uuid4().hex
        followup = store.add_followup(
            conn, entry_id,
            f'{text.strip()[:MAX_HISTORY_CHARS]}\n\n'
            f'Reply with `agt inbox reply {entry_id} --reply-token {token} --text "…"`.',
            reply_token=token,
        )
        cur["followup_seq"] = followup["seq"]
        cur["reply_token"] = token
        cur["waiting_at"] = store._now_iso()
        return _finish(conn, entry_id, imp, "waiting")
    return _finish(conn, entry_id, imp, "failed", "crafter exited without a valid rewrite or follow-up")


def _launch_and_attach(
    conn: psycopg.Connection,
    entry_id: str,
    round_num: int,
    feedback: str | None,
    launch_token: str,
) -> tuple[str, str | None]:
    entry = store.get_entry(conn, entry_id)
    try:
        context = recover_context(entry)
        brief = build_brief(entry, round_num, feedback, context)
        started_at = store._now_iso()
        inflight = start_crafter(entry_id, round_num, brief)
        inflight["started_at"] = started_at
        inflight["allow_followup"] = can_ask_original(entry)
    except OSError as exc:
        with conn.transaction():
            row = store._row(conn, entry_id, lock=True)
            cur_imp = copy.deepcopy(row.get("improve") or {})
            if (
                cur_imp.get("current_round") == round_num
                and cur_imp.get("status") == "starting"
                and (cur_imp.get("starting") or {}).get("token") == launch_token
                and cur_imp.get("rounds")
            ):
                cur_imp.pop("starting", None)
                cur_imp["status"] = "failed"
                cur_imp["rounds"][-1]["status"] = "failed"
                cur_imp["rounds"][-1]["error"] = str(exc)
                store.save_improve(conn, entry_id, cur_imp)
        return "failed", str(exc)

    with conn.transaction():
        row = store._row(conn, entry_id, lock=True)
        cur_imp = copy.deepcopy(row.get("improve") or {})
        if (
            cur_imp.get("current_round") == round_num
            and cur_imp.get("status") == "starting"
            and (cur_imp.get("starting") or {}).get("token") == launch_token
            and cur_imp.get("rounds")
        ):
            cur_imp.pop("starting", None)
            cur_imp["status"] = "running"
            cur_imp["rounds"][-1]["status"] = "running"
            cur_imp["inflight"] = inflight
            store.save_improve(conn, entry_id, cur_imp)
            return "running", None
        err = ((cur_imp.get("rounds") or [{}])[-1].get("error")) or "crafter startup superseded"
    _discard_inflight(inflight)
    return "failed", err


def request_improve(conn: psycopg.Connection, entry_id: str, feedback: str | None = None) -> dict[str, Any]:
    """Record a new improve round and start a detached crafter run."""
    entry_id = store.canonical_id(conn, entry_id)
    advance_entry(conn, entry_id)
    clean_feedback = (feedback or "").strip() or None
    launch_token = uuid.uuid4().hex
    with conn.transaction():
        row = store._row(conn, entry_id, lock=True)
        entry_check = {"kind": row["kind"], "state": row["state"]}
        if not improvable(entry_check):
            raise ConflictError(store._closed_message(row))
        imp = copy.deepcopy(row.get("improve") or {})
        if imp.get("status") in ("starting", "running", "waiting"):
            raise ConflictError(f"{entry_id} is already improving (round {imp.get('current_round') or 1})")
        rounds = list(imp.get("rounds") or [])
        round_num = len(rounds) + 1
        start_seq = store.max_event_seq(conn, entry_id)
        rounds.append({
            "round": round_num,
            "feedback": clean_feedback,
            "at": store._now_iso(),
            "status": "starting",
            "start_seq": start_seq,
        })
        imp = {
            "status": "starting",
            "current_round": round_num,
            "rounds": rounds,
            "starting": {"token": launch_token, "started_at": store._now_iso()},
        }
        store.save_improve(conn, entry_id, imp)

    status, err = _launch_and_attach(conn, entry_id, round_num, clean_feedback, launch_token)
    out: dict[str, Any] = {"entry": entry_id, "round": round_num, "feedback": clean_feedback, "status": status}
    if err:
        out["error"] = err
    return out


def advance_entry(conn: psycopg.Connection, entry_id: str) -> str | None:
    """Advance an active improve round by one step: reap finished runs or resume after a reply."""
    restart: tuple[int, str | None, str] | None = None
    with conn.transaction():
        row = store._row(conn, entry_id, lock=True)
        entry_id = row["id"]
        imp = copy.deepcopy(row.get("improve") or {})
        status = imp.get("status")
        rounds = list(imp.get("rounds") or [])
        if status not in ("starting", "running", "waiting") or not rounds:
            return None
        cur = rounds[-1]

        if status == "starting":
            if not _expired((imp.get("starting") or {}).get("started_at"), STARTUP_GRACE_SECONDS):
                return "starting"
            return _finish(conn, entry_id, imp, "failed", "crafter failed to start")

        if status == "running":
            inflight = imp.get("inflight")
            if inflight and _expired(
                inflight.get("started_at") or cur.get("waiting_at") or cur.get("at"),
                CRAFTER_TIMEOUT_SECONDS,
            ):
                _discard_inflight(inflight)
                return _finish(conn, entry_id, imp, "failed", "crafter timed out. Try Improve again.")
            if inflight and pid_alive(inflight["pid"]):
                return "running"
            result = _read_result(inflight) if inflight else {}
            outcome = _apply_result(conn, entry_id, row, imp, cur, result)
            if inflight:
                _cleanup(inflight)
            return outcome

        if not improvable(row):
            return _finish(conn, entry_id, imp, "failed", f"entry became {row['state']} while waiting")
        followup_seq = int(cur.get("followup_seq") or 0)
        events = _events_after(conn, entry_id, followup_seq)
        if _entry_changed(events):
            return _finish(conn, entry_id, imp, "failed", "entry changed while waiting for facts. Try Improve again.")
        token = cur.get("reply_token")
        replies = [
            event for event in events
            if token and event["type"] == "reply" and (event["body"] or {}).get("reply_token") == token
        ]
        if not replies:
            delivery = row.get("delivery") or {}
            if followup_seq in (delivery.get("failed_seqs") or []):
                return _finish(conn, entry_id, imp, "failed", _followup_failure_reason(delivery))
            if row.get("session_id") and delivery.get("reachability") == "unreachable":
                return _finish(conn, entry_id, imp, "failed", "asking session is unreachable")
            if _expired(cur.get("waiting_at"), REPLY_TIMEOUT_SECONDS):
                return _finish(conn, entry_id, imp, "failed", "the author did not reply within 24 hours")
            return "waiting"

        round_num = int(cur["round"])
        launch_token = uuid.uuid4().hex
        cur["reply_seq"] = replies[-1]["seq"]
        cur["status"] = "starting"
        cur["start_seq"] = store.max_event_seq(conn, entry_id)
        imp["status"] = "starting"
        imp["starting"] = {"token": launch_token, "started_at": store._now_iso()}
        store.save_improve(conn, entry_id, imp)
        restart = (round_num, cur.get("feedback"), launch_token)

    round_num, feedback, launch_token = restart
    launch_status, _ = _launch_and_attach(conn, entry_id, round_num, feedback, launch_token)
    return "restarted" if launch_status == "running" else "failed"


def sweep(conn: psycopg.Connection) -> None:
    """Advance every entry currently starting, running, or waiting on an improve round."""
    rows = conn.execute(
        "SELECT id FROM entries WHERE improve->>'status' IN ('starting', 'running', 'waiting') ORDER BY updated_at"
    ).fetchall()
    for row in rows:
        try:
            advance_entry(conn, row["id"])
        except Exception as exc:
            print(f"improve {row['id']} failed: {exc!r}", file=sys.stderr)
