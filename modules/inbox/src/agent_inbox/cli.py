from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from agent_inbox import artifacts, clarity, db, poll, store, waiting
from agent_inbox.constants import (
    ENGINES,
    EXIT_CONFLICT,
    EXIT_OK,
    EXIT_TIMEOUT,
    EXIT_USAGE,
    KINDS,
    VIAS,
    WAIT_TIMEOUT_SEC,
)
from agent_inbox.errors import InboxError, NotFoundError, ValidationError
from agent_inbox.links import entry_url
from agent_inbox.validate import validate_request, validate_update

WAIT_EXIT = {"answer": EXIT_OK, "followup": EXIT_OK, "timeout": EXIT_TIMEOUT}


class _Parser(argparse.ArgumentParser):
    """argparse exits 2 on bad flags, which would read as not-found; raise a usage error instead."""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise ValidationError(message)


def _add_request_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--file", help="request JSON path (default: stdin). Optional context is Markdown text.")
    p.add_argument("--html-file", help="HTML part, overrides `html` in the request")
    _add_artifact_args(p)


def _add_artifact_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--attach", action="append", metavar="[NAME=]PATH",
        help="store an image, video, audio or text file with the entry; the page shows it as artifact:NAME (repeat)",
    )
    p.add_argument(
        "--embed", action="append", metavar="NAME=URL",
        help="a YouTube or Vimeo video, shown as a player at artifact:NAME (repeat)",
    )


def _add_asker_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--engine", choices=ENGINES)
    p.add_argument("--model")
    p.add_argument("--session-id")
    p.add_argument("--agent", help="ana agent name (defaults to ANA_AGENT)")
    p.add_argument("--item", help="ana item ID (defaults to the sole item claimed in this run)")
    p.add_argument("--cwd", default=None, help="asker working directory (default: current)")


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="agent-inbox")
    sub = p.add_subparsers(dest="cmd", required=True)

    ask = sub.add_parser("ask")
    _add_request_args(ask)
    _add_asker_args(ask)
    ask.add_argument("--wait", action="store_true")
    ask.add_argument("--script", help="ask with no session: never woken, read the answer with `get`")
    ask.add_argument("--timeout", type=float, default=WAIT_TIMEOUT_SEC)

    post = sub.add_parser("post")
    _add_request_args(post)
    _add_asker_args(post)
    post.add_argument("--script", help="name shown as the sender when there is no session")

    wait = sub.add_parser("wait")
    wait.add_argument("id")
    wait.add_argument("--after", type=int, default=0, help="return only follow-ups newer than this seq")
    wait.add_argument("--timeout", type=float, default=WAIT_TIMEOUT_SEC)

    sub.add_parser("serve")
    activity = sub.add_parser("backfill-activity", help="count historical autopilot notices eligible for Activity")
    activity.add_argument("--apply", action="store_true", help="reclassify the matching notices")

    projects = sub.add_parser("backfill-worktree-projects", help="preview historical worktree project corrections")
    projects.add_argument("--apply", action="store_true", help="apply the project corrections")
    projects.add_argument("--map", action="append", nargs=2, default=[], metavar=("OLD", "REPO"),
                          help="map an exact removed worktree path to its main repository path")

    registry_projects = sub.add_parser(
        "backfill-registry-projects",
        help="preview stored project paths rewritten onto the registered project root",
    )
    registry_projects.add_argument("--apply", action="store_true", help="apply the project corrections")

    migrate_ids = sub.add_parser(
        "migrate-entry-ids",
        help="preview renumbering every entry id to <project>-<kind><n>",
    )
    migrate_ids.add_argument("--apply", action="store_true", help="back up, then renumber in one transaction")

    get = sub.add_parser(
        "get",
        help="fetch an entry by id",
        description="Fetch an entry as JSON, or print only named fields with --field.",
        epilog=(
            "Common paths:\n"
            "  state, answer.value, answer.comment, title, detail, asker.item\n\n"
            "Examples:\n"
            "  agt inbox get at-q42 --field state,answer.value\n"
            "  agt inbox get at-q42 --field answer.value\n"
            "  agt inbox get at-q42 --field state --field asker.item"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    get.add_argument("id")
    get.add_argument(
        "--field",
        action="append",
        dest="fields",
        metavar="PATHS",
        help=(
            "comma-separated dotted paths (repeatable), e.g. --field state,answer.value. "
            "One path prints the value alone (raw string, compact JSON, or empty line for null/missing); "
            "several print 'path: value' lines."
        ),
    )

    ls = sub.add_parser("list")
    ls.add_argument("--kind", choices=KINDS)
    ls.add_argument("--state", action="append", dest="states")
    ls.add_argument("--project")
    ls.add_argument("--engine", choices=ENGINES)
    ls.add_argument("--session-id")
    ls.add_argument("--blocker", help="only questions waiting on this blocker key")
    ls.add_argument("--item", help="only entries for this item (asker.item or source.id)")
    ls.add_argument("--agent", help="only entries from this agent (asker.agent)")
    ls.add_argument("--limit", type=int, default=50)
    ls.add_argument("--json", action="store_true")

    poll = sub.add_parser("poll")
    poll.add_argument("--kind", choices=KINDS)
    poll.add_argument("--state", action="append", dest="states")
    poll.add_argument("--project")
    poll.add_argument("--engine", choices=ENGINES)
    poll.add_argument("--session-id")
    poll.add_argument("--limit", type=int, default=50)
    poll.add_argument("--rev", default=None)
    poll.add_argument("--timeout", type=float, default=20)
    poll.add_argument("--follow", action="store_true")

    ans = sub.add_parser("answer")
    ans.add_argument("id")
    ans.add_argument("--value", action="append", required=True, help="repeat for multi")
    ans.add_argument("--comment")
    ans.add_argument("--via", choices=VIAS, default="cli")
    ans.add_argument(
        "--all-blocked", action="store_true",
        help="also answer every other open question on the same blocker key",
    )

    fu = sub.add_parser("followup")
    fu.add_argument("id")
    fu.add_argument("--text", required=True)
    fu.add_argument("--via", choices=VIAS, default="cli")

    rep = sub.add_parser("reply")
    rep.add_argument("id")
    rep.add_argument("--text", required=True)
    rep.add_argument("--html-file")
    rep.add_argument("--reply-token", help="identify the follow-up this reply answers")
    _add_artifact_args(rep)

    upd = sub.add_parser("update")
    upd.add_argument("id")
    _add_request_args(upd)
    upd.add_argument("--json", dest="json_body", help="update JSON string (alternative to --file or stdin)")

    rev = sub.add_parser("revise")
    rev.add_argument("id")
    src = rev.add_mutually_exclusive_group(required=True)
    src.add_argument("--control", help="control JSON")
    src.add_argument("--control-file")

    for name in ("withdraw", "read", "archive"):
        sub.add_parser(name).add_argument("id")

    sup = sub.add_parser("supersede")
    sup.add_argument("id")
    sup.add_argument("--by", required=True)
    return p


def _read_request(args: argparse.Namespace, stdin: bool = True) -> Any:
    json_body = getattr(args, "json_body", None)
    if json_body is not None:
        if args.file:
            raise ValidationError("pass --json or --file, not both")
        raw = json_body
    elif args.file:
        raw = Path(args.file).read_text()
    else:
        raw = sys.stdin.read() if stdin else ""
    data = json.loads(raw) if raw.strip() else {}
    if args.html_file and isinstance(data, dict):
        data["html"] = Path(args.html_file).read_text()
    return data


def _files(args: argparse.Namespace) -> list[dict]:
    """Only files named on the command line are read: the request JSON cannot point at a path."""
    return artifacts.to_items(args.attach, args.embed)


def _ana_run_metadata(run_dir: str | None) -> dict:
    if not run_dir:
        return {}
    try:
        data = json.loads((Path(run_dir) / "meta.json").read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _asker(args: argparse.Namespace) -> dict:
    run_dir = os.environ.get("ANA_RUN_DIR")
    run_meta = _ana_run_metadata(run_dir)
    taken = run_meta.get("taken")
    item = taken[0] if isinstance(taken, list) and len(taken) == 1 and isinstance(taken[0], str) else None
    attendance = os.environ.get("CLAUDE_CODE_SESSION_ATTENDED")
    attended = False if run_dir or attendance == "0" else True if attendance == "1" else None
    engine = args.engine
    if not engine and args.script and not args.session_id:
        run_engine = run_meta.get("engine")
        engine = run_engine if isinstance(run_engine, str) else None
    # A script entry can have a source session without using it to deliver replies.
    origin_var = {
        "claude": "CLAUDE_CODE_SESSION_ID",
        "codex": "CODEX_THREAD_ID",
        "cursor": "CURSOR_CONVERSATION_ID",
        "agy": "AGY_CONVERSATION_ID",
        "dsh": "DSH_SESSION_ID",
    }.get(engine)
    origin_session_id = os.environ.get(origin_var) if run_dir and origin_var else None
    return {
        "engine": engine,
        "model": args.model,
        "session_id": args.session_id,
        "cwd": args.cwd or os.getcwd(),
        "asker_identity": {
            "attended": attended,
            "agent": args.agent if args.agent is not None else os.environ.get("ANA_AGENT"),
            "agent_project": os.environ.get("ANA_PROJECT"),
            "item": args.item if args.item is not None else item,
            "run": Path(run_dir).name if run_dir else None,
            "ana_session_id": os.environ.get("ANA_SESSION_ID"),
            "origin_session_id": origin_session_id,
        },
    }


def _ana_source(asker: dict) -> dict | None:
    """Resolve the item attribution already supplied by ana's unattended callers."""
    root = os.environ.get("ANA_ROOT")
    identity = asker["asker_identity"]
    item = identity["item"]
    if not root or not isinstance(item, str) or not re.fullmatch(r"[0-9]+", item):
        return None
    issues = Path(root) / ".ana" / "issues"
    matches = [*issues.glob(f"{item}-*.md"), *(issues / "closed").glob(f"{item}-*.md")]
    if len(matches) != 1:
        return None
    try:
        parts = matches[0].read_text().split("\n---\n", 1)
    except (OSError, UnicodeError):
        return None
    if len(parts) != 2 or not parts[0].startswith("---\n"):
        return None
    fields = dict(line.split(":", 1) for line in parts[0].splitlines() if line.startswith(("id:", "title:")))
    title = fields.get("title", "").strip()
    if title.startswith('"') and title.endswith('"'):
        title = title[1:-1].replace(r'\"', '"')
    elif title.startswith("'") and title.endswith("'"):
        title = title[1:-1].replace("''", "'")
    if not title or fields.get("id", "").strip().strip("\"'") != item:
        return None
    return {"kind": "ana-issue", "project": identity["agent_project"] or Path(root).name, "id": item, "title": title}


def _waited(event: dict) -> tuple[Any, int]:
    return event, WAIT_EXIT.get(event["event"], EXIT_CONFLICT)


def _table(rows: list[dict]) -> str:
    if not rows:
        return "(no entries)"
    lines = []
    for r in rows:
        project = os.path.basename(r["asker"]["project"] or "") or "-"
        lines.append(
            f"{r['id']}  {r['kind']:<4}  {r['state']:<11}  {r['priority']:<6}  {project:<16.16}  {r['title'][:60]}"
        )
    return "\n".join(lines)


def _warn_clarity(request: dict, files: list[dict], *, question: bool) -> None:
    kinds = {file["kind"] for file in files}
    measures = clarity.measure(
        request, attached=bool(kinds & {"image", "video", "embed"}), text_attached="text" in kinds,
        question=question,
    )
    for name, value in measures.items():
        limit = clarity.LIMITS[name]
        if value > limit:
            print(f"warning: inbox clarity: {name}: {value} (limit {limit})", file=sys.stderr)


def _warn_unplaced(entry: dict, items: list[dict], page: str | None) -> None:
    """Name the pictures, clips and sounds nothing places: the page shows them, but apart from what they are about.

    With no html page, a hosted player shows above the answer by itself, and the text cannot draw one."""
    loose = artifacts.unplaced(entry, items, page)
    media = [item["name"] for item in loose if item["kind"] in artifacts.MEDIA]
    players = [item["name"] for item in loose if item["kind"] == "embed" and page]
    if media:
        _warn(media, f"shown on its own above the answer; put it where the text asks about it: "
            f"![caption](artifact:{media[0]})")
    if players:
        _warn(players, f"only a link above the answer; put it in the html page: {{{{artifact:{players[0]}}}}}")


def _warn(names: list[str], how: str) -> None:
    print(f"warning: inbox clarity: media_not_placed: {', '.join(names)} ({how})", file=sys.stderr)


def _parse_fields(raw_fields: list[str]) -> list[str]:
    paths = [part.strip() for raw in raw_fields for part in raw.split(",") if part.strip()]
    if not paths:
        raise ValidationError("--field needs at least one field path")
    for path in paths:
        if any(not seg for seg in path.split(".")):
            raise ValidationError(f"invalid field path {path!r}")
    return paths


def _resolve_field(entry: dict, path: str) -> Any:
    parts = path.split(".")
    top = parts[0]
    if top not in entry:
        keys = ", ".join(sorted(entry))
        raise NotFoundError(f"unknown field {top!r}; top-level keys: {keys}")
    cur: Any = entry[top]
    for seg in parts[1:]:
        if not isinstance(cur, dict) or seg not in cur:
            return None
        cur = cur[seg]
    return cur


def _format_field_value(value: Any, *, single_line: bool) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        if single_line and ("\n" in value or "\r" in value):
            return json.dumps(value)
        return value
    return json.dumps(value, separators=(",", ":"))


def _get_fields(entry: dict, paths: list[str]) -> str:
    values = [_resolve_field(entry, path) for path in paths]
    if len(paths) == 1:
        return _format_field_value(values[0], single_line=False)
    return "\n".join(
        f"{path}: {_format_field_value(val, single_line=True)}"
        for path, val in zip(paths, values)
    )


def _no_hint() -> bool:
    return os.environ.get("AGENT_INBOX_NO_HINT", "").strip().lower() in ("1", "true", "yes")


def _dispatch(args: argparse.Namespace) -> tuple[Any, int]:
    cmd = args.cmd
    if cmd == "wait":
        return _waited(waiting.wait_for(args.id, after=args.after, timeout=args.timeout))
    if cmd == "serve":
        from agent_inbox.serve import run
        run()
        return {"ok": True}, EXIT_OK

    with db.connect() as conn:
        if cmd in {"ask", "post"}:
            raw = _read_request(args)
            asker = _asker(args)
            if cmd == "ask" and args.script == "autopilot" and isinstance(raw, dict) and "source" not in raw:
                raw["source"] = _ana_source(asker)
            project = asker["asker_identity"]["agent_project"] or Path(store.project_root(asker["cwd"])).name
            req = validate_request(raw, cmd, script=args.script, project=project)
            files = _files(args)
            wait = cmd == "ask" and args.wait
            _warn_clarity({"project": Path(asker["cwd"]).name, **raw, **req}, files, question=cmd == "ask")
            _warn_unplaced(req, files, req.get("html"))
            entry = store.create_entry(
                conn, cmd, req, mode="wait" if wait else "resume", script=args.script,
                files=files, **asker,
            )
            url = entry_url(entry["id"])
            if not wait:
                return {"entry": entry["id"], "state": entry["state"], "url": url}, EXIT_OK
            # The answer is the only stdout in wait mode; the link goes to stderr now.
            print(json.dumps({"entry": entry["id"], "url": url}), file=sys.stderr, flush=True)
        elif cmd == "backfill-activity":
            return {"matched": store.backfill_activity(conn, apply=args.apply), "applied": args.apply}, EXIT_OK
        elif cmd == "backfill-worktree-projects":
            changes = store.backfill_worktree_projects(conn, dict(args.map), apply=args.apply)
            return {"changes": changes, "applied": args.apply}, EXIT_OK
        elif cmd == "backfill-registry-projects":
            changes = store.backfill_registry_projects(conn, apply=args.apply)
            return {"changes": changes, "applied": args.apply}, EXIT_OK
        elif cmd == "migrate-entry-ids":
            from agent_inbox import migrate_ids
            if not args.apply:
                return migrate_ids.run_preview(conn), EXIT_OK
            result = migrate_ids.run_apply(conn, take_backup=True)
            return {**result, "applied": True}, EXIT_OK
        elif cmd == "get":
            if args.fields is not None:
                paths = _parse_fields(args.fields)
                return _get_fields(store.get_entry(conn, args.id), paths), EXIT_OK
            entry = store.get_entry(conn, args.id)
            if not _no_hint():
                print(
                    "hint: --field state,answer.value prints only those (agt inbox get --help)",
                    file=sys.stderr,
                )
            return entry, EXIT_OK
        elif cmd == "list":
            rows = store.list_entries(
                conn, kind=args.kind, states=args.states, project=args.project,
                engine=args.engine, session_id=args.session_id, blocker=args.blocker,
                item=args.item, agent=args.agent, limit=args.limit,
            )
            return (rows if args.json else _table(rows)), EXIT_OK
        elif cmd == "answer":
            value = args.value[0] if len(args.value) == 1 else args.value
            if args.all_blocked:
                return store.answer_blocker(conn, args.id, value, comment=args.comment, via=args.via), EXIT_OK
            return store.answer(conn, args.id, value, comment=args.comment, via=args.via), EXIT_OK
        elif cmd == "followup":
            return store.add_followup(conn, args.id, args.text, via=args.via), EXIT_OK
        elif cmd == "reply":
            html = Path(args.html_file).read_text() if args.html_file else None
            return store.add_reply(conn, args.id, args.text, html=html, files=_files(args), reply_token=args.reply_token), EXIT_OK
        elif cmd == "update":
            files = _files(args)
            has_json = getattr(args, "json_body", None) is not None
            fields = validate_update(_read_request(args, stdin=not files and not has_json), allow_empty=bool(files))
            done = store.update_entry(conn, args.id, fields, files=files)
            entry = store.get_entry(conn, args.id)
            _warn_unplaced(entry, entry.get("artifacts") or [], store.current_html(entry))
            return done, EXIT_OK
        elif cmd == "revise":
            raw = args.control if args.control is not None else Path(args.control_file).read_text()
            return store.revise(conn, args.id, json.loads(raw)), EXIT_OK
        elif cmd == "withdraw":
            return store.withdraw(conn, args.id), EXIT_OK
        elif cmd == "supersede":
            return store.supersede(conn, args.id, by=args.by), EXIT_OK
        elif cmd == "read":
            return store.mark_read(conn, args.id), EXIT_OK
        elif cmd == "archive":
            return store.archive(conn, args.id), EXIT_OK

    # Only `ask --wait` reaches here: the entry is created and committed, so the waiter can see it.
    return _waited(waiting.wait_for(entry["id"], timeout=args.timeout))


def _filters(args: argparse.Namespace) -> dict:
    return {
        "kind": args.kind,
        "states": args.states,
        "project": args.project,
        "engine": args.engine,
        "session_id": args.session_id,
        "limit": args.limit,
    }


def _print_line(snap: dict) -> bool:
    try:
        print(json.dumps(snap), flush=True)
    except BrokenPipeError:
        _silence_stdout()
        return False
    return True


def _silence_stdout() -> None:
    """Point stdout at /dev/null so Python's exit flush does not raise on a closed pipe."""
    try:
        null = os.open(os.devnull, os.O_WRONLY)
    except OSError:
        return
    try:
        os.dup2(null, sys.stdout.fileno())
    except (AttributeError, OSError, ValueError):
        pass
    finally:
        os.close(null)


def _poll(args: argparse.Namespace) -> int:
    if args.timeout < 0:
        raise ValidationError("timeout must be >= 0")
    if args.follow and args.rev is not None:
        raise ValidationError("poll --follow does not take --rev")
    filters = _filters(args)
    try:
        if args.follow:
            for snap in poll.follow(**filters):
                if not _print_line(snap):
                    return EXIT_OK
            return EXIT_OK
        snap = poll.poll_snapshot(since=args.rev, timeout=args.timeout, **filters)
    except BrokenPipeError:
        _silence_stdout()
        return EXIT_OK
    if not _print_line(snap):
        return EXIT_OK
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        if args.cmd == "poll":
            return _poll(args)
        out, code = _dispatch(args)
    except InboxError as e:
        print(f"agent-inbox: {e}", file=sys.stderr)
        return e.exit_code
    except (OSError, json.JSONDecodeError) as e:
        print(f"agent-inbox: {e}", file=sys.stderr)
        return EXIT_USAGE
    print(out if isinstance(out, str) else json.dumps(out))
    return code


if __name__ == "__main__":
    sys.exit(main())
