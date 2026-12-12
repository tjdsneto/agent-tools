from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import psycopg

from agent_inbox import reach, store, topics
from agent_inbox.errors import ConflictError

ALLOWED_TOOLS = (
    "Read",
    "Skill",
    "Bash(agt inbox get:*)",
    "Bash(agt inbox update:*)",
    "Bash(agt inbox followup:*)",
)
TOOLS_LIST = "Read,Bash,Skill"

MAX_TRANSCRIPT_CHARS = 10_000
MAX_FIRST_USER_CHARS = 1_000
MAX_ANA_DOC_CHARS = 6_000
STARTUP_GRACE_SECONDS = 30.0
_SAFE_ID = re.compile(r"[A-Za-z0-9_.-]+")

# Crafter processes this serve started. Same zombie-reaping reason as dispatch._children.
_children: dict[int, subprocess.Popen] = {}


def pid_alive(pid: int) -> bool:
    child = _children.get(pid)
    if child is not None:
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


def can_ask_original(entry: dict) -> bool:
    """Whether the original asking session or ana agent can receive a follow-up."""
    asker = entry.get("asker") or {}
    if asker.get("session_id"):
        return True
    return entry["kind"] == "ask" and bool(asker.get("agent")) and bool(asker.get("item"))


def _repo_root() -> Path | None:
    root = Path(__file__).resolve().parents[4]
    return root if (root / "skills" / "inbox-craft" / "SKILL.md").is_file() else None


def _work_dir() -> Path:
    path = Path(os.environ.get("TMPDIR", "/tmp")) / "agent-inbox"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _claude_projects_dir() -> Path:
    env = os.environ.get("AGENT_INBOX_CLAUDE_PROJECTS_DIR")
    return Path(env) if env else Path.home() / ".claude" / "projects"


def _codex_sessions_dir() -> Path:
    env = os.environ.get("AGENT_INBOX_CODEX_SESSIONS_DIR")
    return Path(env) if env else Path.home() / ".codex" / "sessions"


def _find_transcript(session_id: str, engine: str | None) -> Path | None:
    if not session_id or not _SAFE_ID.fullmatch(session_id):
        return None
    if engine in (None, "claude"):
        root = _claude_projects_dir()
        if root.is_dir():
            matches = sorted(root.glob(f"*/{session_id}.jsonl"), key=lambda p: p.stat().st_mtime)
            if matches:
                return matches[-1]
    if engine in (None, "codex"):
        root = _codex_sessions_dir()
        if root.is_dir():
            matches = sorted(root.glob(f"*/*/*/rollout-*-{session_id}.jsonl"), key=lambda p: p.stat().st_mtime)
            if matches:
                return matches[-1]
    return None


def _text_from_content(content: Any) -> str:
    if isinstance(content, str):
        return re.sub(r"<[^>]+>", "", content).strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") in ("text", "input_text", "output_text"):
                txt = (block.get("text") or "").strip()
                if txt:
                    parts.append(txt)
        return " ".join(parts).strip()
    return ""


def _read_transcript_excerpt(path: Path) -> tuple[str, str | None]:
    messages: list[str] = []
    first_user: str | None = None
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                msg_type = obj.get("type")
                if msg_type in ("user", "assistant"):
                    msg = obj.get("message") if isinstance(obj.get("message"), dict) else obj
                    text = _text_from_content(msg.get("content", "") if isinstance(msg, dict) else "")
                elif msg_type == "response_item" and isinstance(obj.get("payload"), dict):
                    payload = obj["payload"]
                    role = (payload.get("role") or "").lower()
                    if role not in ("user", "assistant"):
                        continue
                    msg_type = role
                    text = _text_from_content(payload.get("content", ""))
                else:
                    role = (obj.get("role") or "").lower()
                    if role not in ("user", "assistant"):
                        continue
                    msg_type = role
                    text = _text_from_content(obj.get("content", ""))
                if not text:
                    continue
                if msg_type == "user" and first_user is None:
                    first_user = text[:MAX_FIRST_USER_CHARS]
                messages.append(f"[{msg_type.upper()}]: {text[:800]}")
    except OSError:
        return "", None
    blob = "\n".join(messages)
    if len(blob) > MAX_TRANSCRIPT_CHARS:
        blob = blob[-MAX_TRANSCRIPT_CHARS:]
    return blob, first_user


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
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    if len(text) > limit:
        return text[:limit] + "\n… [truncated]"
    return text


def recover_context(entry: dict) -> dict[str, Any]:
    """Read-only context recovery from the registry/transcript or ana item/run."""
    asker = entry.get("asker") or {}
    session_id = asker.get("session_id")
    engine = asker.get("engine")
    ctx: dict[str, Any] = {
        "session": None,
        "topic_context": None,
        "transcript_path": None,
        "transcript_first_user": None,
        "transcript_excerpt": "",
        "ana_item_path": None,
        "ana_item": "",
        "ana_run_report_path": None,
        "ana_run_report": "",
        "sources": [],
    }
    if session_id:
        try:
            ctx["session"] = reach.resolve(session_id)
        except Exception:
            ctx["session"] = None
        resolved_engine = (ctx["session"] or {}).get("agent_type") or engine
        if resolved_engine:
            tc = topics.registry("topic-context", f"--type={resolved_engine}", f"--session-id={session_id}")
            if isinstance(tc, str) and tc.strip():
                ctx["topic_context"] = tc.strip()
        transcript = _find_transcript(session_id, resolved_engine)
        if transcript is not None:
            ctx["transcript_path"] = str(transcript)
            ctx["sources"].append(str(transcript))
            excerpt, first_user = _read_transcript_excerpt(transcript)
            ctx["transcript_first_user"] = first_user
            ctx["transcript_excerpt"] = excerpt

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
                    matches = sorted(ana_root.glob(pattern))
                    if matches:
                        ctx["ana_item_path"] = str(matches[0])
                        ctx["ana_item"] = _read_bounded(matches[0])
                        ctx["sources"].append(str(matches[0]))
                        break
            if isinstance(run, str) and _SAFE_ID.fullmatch(run):
                run_dir = ana_root / ".ana" / "runs" / run
                for name in ("report.md", "prompt.md"):
                    cand = run_dir / name
                    if cand.is_file():
                        ctx["ana_run_report_path"] = str(cand)
                        ctx["ana_run_report"] = _read_bounded(cand)
                        ctx["sources"].append(str(cand))
                        break
    return ctx


def build_brief(entry: dict, round_num: int, feedback: str | None, context: dict[str, Any]) -> str:
    """Build the self-contained improve brief for the detached crafter run."""
    eid = entry["id"]
    root = _repo_root()
    craft_skill = str(root / "skills" / "inbox-craft" / "SKILL.md") if root else "skills/inbox-craft/SKILL.md"
    inbox_skill = str(root / "skills" / "agent-inbox" / "SKILL.md") if root else "skills/agent-inbox/SKILL.md"
    can_ask = can_ask_original(entry)

    lines: list[str] = [
        f"You are running inbox-craft in IMPROVE MODE for inbox entry `{eid}` ({entry['kind']}).",
        f"Read `{craft_skill}` (especially Improve mode) and `{inbox_skill}` first, then rewrite this entry.",
        "",
        f"## Improve round: {round_num}",
    ]
    if round_num == 1:
        lines.append(
            "The current version on the page is NOT good enough. Rewrite it to meet the `agent-inbox` cold-reader "
            "bar: a clear one-line question/title, a two- or three-sentence 'where we are' summary, a `## Context` "
            "section opening `detail` (goal, prior steps/answers, terms explained in plain words), a short technical "
            "section last, and a before/after diagram in `html` if this approves a design change."
        )
    else:
        lines.append(
            f"Round {round_num}: Tiago clicked Improve again, which means the earlier rewrite was STILL NOT GOOD ENOUGH. "
            "Push noticeably further toward simplification: shorten the visible layer (title and summary), move background "
            "and details into folded/lower layers, add a diagram or simplify an existing picture, and replace technical or "
            "internal terms with plainer everyday words."
        )
    if feedback:
        lines.extend(["", f"## Tiago's feedback (takes precedence over defaults)", feedback])

    lines.extend([
        "",
        "## Current entry",
        f"- id: {eid}",
        f"- kind: {entry['kind']}",
        f"- state: {entry['state']}",
        f"- priority: {entry.get('priority')}",
        f"- title: {entry.get('title')}",
        f"- summary: {entry.get('summary') or ''}",
        "",
        "### Current detail",
        entry.get("detail") or "(empty)",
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
            json.dumps(entry["control"], indent=2),
        ])
    if entry.get("topic_path"):
        lines.extend(["", "### Topic path", json.dumps(entry["topic_path"])])
    if entry.get("artifacts"):
        lines.extend(["", "### Stored artifacts", json.dumps(entry["artifacts"])])
    if entry.get("review"):
        lines.extend(["", "### Previous review note", json.dumps(entry["review"])])

    thread = entry.get("thread") or []
    lines.extend(["", "## Thread (follow-ups and replies)"])
    if thread:
        for ev in thread:
            lines.append(f"- [{ev.get('seq')}] {ev.get('type')} ({ev.get('via')}, {ev.get('at')}): {ev.get('text')}")
    else:
        lines.append("(no messages yet)")

    revisions = entry.get("revisions") or []
    updates = entry.get("updates") or []
    prior_rounds = (entry.get("improve") or {}).get("rounds") or []
    if revisions or updates or len(prior_rounds) > 1:
        lines.extend(["", "## Revisions and prior rounds"])
        for rev in revisions:
            lines.append(f"- revise [{rev.get('seq')}] at {rev.get('at')}: {json.dumps(rev.get('old'))}")
        for upd in updates:
            lines.append(f"- update [{upd.get('seq')}] fields={upd.get('fields')} old={json.dumps(upd.get('old'))}")
        for r in prior_rounds[:-1]:
            lines.append(f"- improve round {r.get('round')} ({r.get('status')}): feedback={r.get('feedback')!r}")

    lines.extend(["", "## Recovered context (read-only)"])
    asker = entry.get("asker") or {}
    lines.append(f"- asker: {json.dumps(asker)}")
    if context.get("topic_context"):
        lines.append(f"- topic context: {context['topic_context']}")
    if context.get("session"):
        sess = context["session"]
        lines.append(f"- registry resolve: agent_type={sess.get('agent_type')}, directory={sess.get('directory')}, alive={sess.get('alive')}")
    if context.get("transcript_path"):
        lines.append(f"- transcript file (Read for more): {context['transcript_path']}")
    if context.get("transcript_first_user"):
        lines.append(f"- first user message: {context['transcript_first_user']}")
    if context.get("transcript_excerpt"):
        lines.extend(["", "### Session transcript excerpt", context["transcript_excerpt"]])
    if context.get("ana_item_path"):
        lines.extend(["", f"### Ana item ({context['ana_item_path']})", context.get("ana_item") or ""])
    if context.get("ana_run_report_path"):
        lines.extend(["", f"### Ana run report ({context['ana_run_report_path']})", context.get("ana_run_report") or ""])

    lines.extend([
        "",
        "## Rules and allowed actions",
        "- Never invent facts, options, or outcomes.",
        "- Never change `control` (option ids, labels, or type).",
        "- Only `title`, `summary`, `detail`, and `html` may be updated via `agt inbox update`.",
        f"- Save your rewrite with: `agt inbox update {eid} --json '<JSON>'`",
    ])
    if can_ask:
        lines.append(
            "- If your cold read leaves critical gaps you cannot fill from the entry, thread, or recovered sources, "
            f"send ONE follow-up to the original session with `agt inbox followup {eid} --text \"...\"` naming the exact "
            "missing facts, and STOP without calling `agt inbox update`. The inbox will restart this round once the reply arrives."
        )
    else:
        lines.append(
            "- This entry has no reachable asking session or ana agent, so do NOT call `agt inbox followup`. "
            "Rewrite as clearly as possible from the available material and name any unfillable gap plainly."
        )
    return "\n".join(lines) + "\n"


def _claude_bin() -> str:
    return os.environ.get("AGENT_INBOX_CLAUDE") or shutil.which("claude") or "claude"


def crafter_argv(brief: str) -> list[str]:
    return [
        _claude_bin(),
        "-p",
        brief,
        "--output-format",
        "json",
        "--permission-mode",
        "dontAsk",
        "--tools",
        TOOLS_LIST,
        "--allowedTools",
        ",".join(ALLOWED_TOOLS),
        "--strict-mcp-config",
        "--no-session-persistence",
    ]


def start_crafter(entry_id: str, round_num: int, brief: str) -> dict[str, Any]:
    """Launch a detached headless `claude -p` crafter run and return immediately."""
    stem = _work_dir() / f"improve-{entry_id}-r{round_num}-{uuid.uuid4().hex[:8]}"
    msg, out, err = (stem.with_suffix(s) for s in (".msg", ".out", ".err"))
    msg.write_text(brief, encoding="utf-8")
    env = dict(os.environ)
    env["CLAUDE_CODE_SESSION_ATTENDED"] = "0"
    for key in ("ANA_RUN_DIR", "ANA_AGENT", "ANA_PROJECT", "ANA_SESSION_ID"):
        env.pop(key, None)
    root = _repo_root()
    if root and (root / "agt" / "agt").is_file():
        env["PATH"] = f"{root / 'agt'}:{env.get('PATH', '')}"
    with out.open("w", encoding="utf-8") as fh, err.open("w", encoding="utf-8") as eh:
        proc = subprocess.Popen(
            crafter_argv(brief),
            stdout=fh,
            stderr=eh,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            cwd=str(root) if root else None,
            env=env,
        )
    _children[proc.pid] = proc
    return {
        "round": round_num,
        "pid": proc.pid,
        "msg": str(msg),
        "out": str(out),
        "err": str(err),
        "started_at": store._now_iso(),
    }


def _read_text(path: str | None) -> str:
    if not path:
        return ""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _crafter_error(inflight: dict | None) -> str | None:
    if not inflight:
        return None
    out = _read_text(inflight.get("out"))
    err = _read_text(inflight.get("err"))
    for key in ("msg", "out", "err"):
        if inflight.get(key):
            Path(inflight[key]).unlink(missing_ok=True)
    if err.strip():
        return err.strip()[-400:]
    if out.strip():
        try:
            data = json.loads(out)
            if isinstance(data, dict) and data.get("is_error") and data.get("result"):
                return str(data["result"])[-400:]
        except json.JSONDecodeError:
            pass
    return None


def _events_after(conn: psycopg.Connection, entry_id: str, seq: int) -> list[dict]:
    return conn.execute(
        "SELECT seq, type, body FROM events WHERE entry_id = %s AND seq > %s ORDER BY seq",
        (entry_id, seq),
    ).fetchall()


def _starting_expired(starting: dict | None) -> bool:
    if not isinstance(starting, dict):
        return True
    raw = starting.get("started_at")
    if not isinstance(raw, str) or not raw:
        return True
    try:
        started = datetime.fromisoformat(raw)
    except ValueError:
        return True
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - started).total_seconds() >= STARTUP_GRACE_SECONDS


def _discard_inflight(inflight: dict) -> None:
    pid = inflight.get("pid")
    if isinstance(pid, int):
        child = _children.pop(pid, None)
        if child is not None:
            try:
                child.terminate()
            except OSError:
                pass
        else:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
    for key in ("msg", "out", "err"):
        if inflight.get(key):
            Path(inflight[key]).unlink(missing_ok=True)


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


def _apply_reaped_events(
    conn: psycopg.Connection,
    entry_id: str,
    imp: dict,
    cur: dict,
    err: str | None,
    default_error: str,
) -> str:
    events = _events_after(conn, entry_id, int(cur.get("start_seq") or 0))
    updates = [e for e in events if e["type"] == "update"]
    followups = [e for e in events if e["type"] == "followup"]
    imp.pop("inflight", None)
    imp.pop("starting", None)
    if updates:
        cur["status"] = "done"
        cur["completed_at"] = store._now_iso()
        imp["status"] = "done"
        store.save_improve(conn, entry_id, imp)
        return "done"
    if followups:
        cur["status"] = "waiting"
        cur["followup_seq"] = followups[-1]["seq"]
        imp["status"] = "waiting"
        store.save_improve(conn, entry_id, imp)
        return "waiting"
    cur["status"] = "failed"
    cur["error"] = err or default_error
    imp["status"] = "failed"
    store.save_improve(conn, entry_id, imp)
    return "failed"


def _launch_and_attach(
    conn: psycopg.Connection,
    entry_id: str,
    round_num: int,
    feedback: str | None,
    launch_token: str,
) -> tuple[str, str | None]:
    entry = store.get_entry(conn, entry_id)
    context = recover_context(entry)
    brief = build_brief(entry, round_num, feedback, context)
    try:
        inflight = start_crafter(entry_id, round_num, brief)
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
        imp = copy.deepcopy(row.get("improve") or {})
        status = imp.get("status")
        rounds = list(imp.get("rounds") or [])
        if status not in ("starting", "running", "waiting") or not rounds:
            return None
        cur = rounds[-1]

        if status == "starting":
            if not _starting_expired(imp.get("starting")):
                return "starting"
            return _apply_reaped_events(conn, entry_id, imp, cur, None, "crafter failed to start")

        if status == "running":
            inflight = imp.get("inflight")
            if inflight and pid_alive(inflight["pid"]):
                return "running"
            err = _crafter_error(inflight)
            return _apply_reaped_events(
                conn, entry_id, imp, cur, err, "crafter exited without updating or asking"
            )

        # status == "waiting": wait for a reply after followup_seq
        if not improvable(row):
            cur["status"] = "failed"
            cur["error"] = f"entry became {row['state']} while waiting"
            imp["status"] = "failed"
            store.save_improve(conn, entry_id, imp)
            return "failed"
        followup_seq = int(cur.get("followup_seq") or 0)
        replies = [e for e in _events_after(conn, entry_id, followup_seq) if e["type"] == "reply"]
        if not replies:
            delivery = row.get("delivery") or {}
            failed_seqs = set(delivery.get("failed_seqs") or [])
            delivered_seq = int(delivery.get("delivered_seq") or 0)
            has_session = bool(row.get("session_id"))
            if followup_seq in failed_seqs:
                cur["status"] = "failed"
                cur["error"] = _followup_failure_reason(delivery)
                imp["status"] = "failed"
                store.save_improve(conn, entry_id, imp)
                return "failed"
            if has_session and delivered_seq < followup_seq and delivery.get("reachability") == "unreachable":
                cur["status"] = "failed"
                cur["error"] = "asking session is unreachable"
                imp["status"] = "failed"
                store.save_improve(conn, entry_id, imp)
                return "failed"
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
