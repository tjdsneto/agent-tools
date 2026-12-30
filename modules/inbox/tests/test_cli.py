import io
import json
import threading
import time

import pytest

from agent_inbox import db, dispatch, store
from agent_inbox.cli import main
from agent_inbox.constants import EXIT_CONFLICT, EXIT_IO, EXIT_NOT_FOUND, EXIT_OK, EXIT_TIMEOUT, EXIT_USAGE

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}
ASKER = ["--engine", "claude", "--session-id", "s-1"]


def stdin(monkeypatch, payload):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))


def out(capsys):
    return json.loads(capsys.readouterr().out)


def test_ask_answer_get_roundtrip(inbox_db, monkeypatch, capsys):
    stdin(monkeypatch, {"title": "Which split?", "control": CHOICE})
    assert main(["ask", *ASKER]) == EXIT_OK
    eid = out(capsys)["entry"]
    assert main(["answer", eid, "--value", "b", "--comment", "thin", "--via", "web"]) == EXIT_OK
    capsys.readouterr()
    assert main(["answer", eid, "--value", "a"]) == EXIT_CONFLICT
    assert "already answered via web" in capsys.readouterr().err
    assert main(["get", eid]) == EXIT_OK
    got = out(capsys)
    assert got["answer"]["value"] == "b" and got["state"] == "answered"


@pytest.mark.parametrize("verb", ["ask", "post", "update"])
def test_context_roundtrips(inbox_db, monkeypatch, capsys, verb):
    context = "## Background\n\nThe previous run worked."
    payload = {"title": "Run report", "context": context}
    if verb == "update":
        stdin(monkeypatch, {"title": "Run report", "control": CHOICE, "context": "old"})
        assert main(["ask", *ASKER]) == EXIT_OK
        eid = out(capsys)["entry"]
        stdin(monkeypatch, {"context": context})
        assert main(["update", eid]) == EXIT_OK
        assert out(capsys)["fields"] == ["context"]
    else:
        if verb == "ask":
            payload["control"] = CHOICE
            payload["source"] = {"kind": "ana-issue", "project": "agent-tools", "id": "0111", "title": "Fixture"}
        stdin(monkeypatch, payload)
        assert main([verb, "--script", "fixture"]) == EXIT_OK
        eid = out(capsys)["entry"]
    assert main(["get", eid]) == EXIT_OK
    assert out(capsys)["context"] == context


@pytest.mark.parametrize("kind, flags", [("ask", ASKER), ("post", ["--script", "nightly"])])
def test_send_warns_about_bare_local_file_without_blocking(kind, flags, inbox_db, monkeypatch, capsys):
    payload = {"title": "Rollout needs review", "detail": "Item: `/Users/example/projects/rollout.md`"}
    if kind == "ask":
        payload["control"] = CHOICE
    stdin(monkeypatch, payload)
    assert main([kind, *flags]) == EXIT_OK
    result = capsys.readouterr()
    assert json.loads(result.out)["entry"]
    assert "warning: inbox clarity: file_pointer_only" in result.err
    assert ("warning: inbox clarity: title_missing_question_mark" in result.err) == (kind == "ask")


def test_text_attachment_counts_as_material(inbox_db, monkeypatch, capsys, tmp_path):
    report = tmp_path / "rollout.md"
    report.write_text("The rollout finished in staging. The error rate stayed flat.")
    stdin(monkeypatch, {"title": "Rollout report", "detail": f"Item: `{report}`"})
    assert main(["post", "--script", "nightly", "--attach", str(report)]) == EXIT_OK
    result = capsys.readouterr()
    assert json.loads(result.out)["entry"]
    assert "file_pointer_only" not in result.err


def test_multi_answer_repeats_value(inbox_db, monkeypatch, capsys):
    multi = {"type": "multi", "options": [{"id": "x", "label": "X"}, {"id": "y", "label": "Y"}]}
    stdin(monkeypatch, {"title": "Which ones?", "control": multi})
    main(["ask", *ASKER])
    eid = out(capsys)["entry"]
    assert main(["answer", eid, "--value", "x", "--value", "y"]) == EXIT_OK
    assert out(capsys)["value"] == ["x", "y"]


def test_ask_without_session_is_usage_error(inbox_db, monkeypatch, capsys):
    stdin(monkeypatch, {"title": "t", "control": CHOICE})
    assert main(["ask", "--engine", "claude"]) == EXIT_USAGE
    assert "--session-id" in capsys.readouterr().err


def test_bad_flags_are_usage_not_not_found(inbox_db, capsys):
    assert main(["answer"]) == EXIT_USAGE
    assert main(["ask", "--engine", "hermes", "--session-id", "x"]) == EXIT_USAGE


def test_unknown_entry_is_not_found(inbox_db, capsys):
    assert main(["get", "ib-zzzz"]) == EXIT_NOT_FOUND


def test_store_down_is_io(monkeypatch, capsys):
    monkeypatch.setenv("AGENT_INBOX_DSN", "host=127.0.0.1 port=1 dbname=nope connect_timeout=1")
    assert main(["list"]) == EXIT_IO


def test_post_list_read_archive(inbox_db, monkeypatch, capsys):
    stdin(monkeypatch, {"title": "Nightly run done", "summary": "3 projects, 0 failures"})
    assert main(["post", "--script", "nightly"]) == EXIT_OK
    eid = out(capsys)["entry"]
    assert main(["list", "--json", "--kind", "post"]) == EXIT_OK
    assert [e["id"] for e in out(capsys)] == [eid]
    assert main(["list"]) == EXIT_OK
    assert eid in capsys.readouterr().out
    assert main(["read", eid]) == EXIT_OK and out(capsys)["state"] == "read"
    assert main(["archive", eid]) == EXIT_OK and out(capsys)["state"] == "archived"


def test_thread_commands(inbox_db, monkeypatch, capsys, tmp_path):
    stdin(monkeypatch, {"title": "Which split?", "control": CHOICE})
    main(["ask", *ASKER])
    eid = out(capsys)["entry"]
    assert main(["followup", eid, "--text", "why not C?", "--via", "telegram"]) == EXIT_OK
    capsys.readouterr()
    html = tmp_path / "r.html"
    html.write_text("<p>why</p>")
    assert main(["reply", eid, "--text", "C breaks the tray", "--html-file", str(html)]) == EXIT_OK
    capsys.readouterr()
    new = {"type": "choice", "options": [*CHOICE["options"], {"id": "c", "label": "C"}]}
    assert main(["revise", eid, "--control", json.dumps(new)]) == EXIT_OK
    capsys.readouterr()
    main(["get", eid])
    got = out(capsys)
    assert len(got["thread"]) == 2 and got["thread"][1]["html"] == "<p>why</p>"
    assert len(got["control"]["options"]) == 3


def test_get_returns_sequenced_followups_for_an_ana_question(inbox_db, monkeypatch, capsys):
    stdin(monkeypatch, {"title": "Which split?", "control": CHOICE, "topic": "tp-fixture"})
    assert main(["ask", "--script", "autopilot", "--agent", "worker", "--item", "0110"]) == EXIT_OK
    eid = out(capsys)["entry"]
    sent = []
    for message in ("Show the options", "Which would you choose?"):
        assert main(["followup", eid, "--text", message, "--via", "web"]) == EXIT_OK
        sent.append((out(capsys)["seq"], message))

    assert main(["get", eid]) == EXIT_OK
    got = out(capsys)
    assert got["asker"]["session_id"] is None
    assert got["state"] == "open"
    assert [(event["seq"], event["text"]) for event in got["thread"] if event["type"] == "followup"] == sent
    assert sent[0][0] < sent[1][0]


def test_update_writes_the_question_text(inbox_db, monkeypatch, capsys):
    stdin(monkeypatch, {"title": "Which split?", "summary": "old", "control": CHOICE})
    main(["ask", *ASKER])
    eid = out(capsys)["entry"]
    stdin(monkeypatch, {"detail": "the prompts", "summary": "shorter"})
    assert main(["update", eid]) == EXIT_OK
    assert out(capsys)["fields"] == ["detail", "summary"]
    assert main(["get", eid]) == EXIT_OK
    got = out(capsys)
    assert got["detail"] == "the prompts" and got["summary"] == "shorter" and got["title"] == "Which split?"
    assert main(["answer", eid, "--value", "a"]) == EXIT_OK
    capsys.readouterr()
    stdin(monkeypatch, {"summary": "too late"})
    assert main(["update", eid]) == EXIT_CONFLICT


def test_withdraw_and_supersede(inbox_db, monkeypatch, capsys):
    ids = []
    for _ in range(3):
        stdin(monkeypatch, {"title": "q", "control": CHOICE})
        main(["ask", *ASKER])
        ids.append(out(capsys)["entry"])
    assert main(["withdraw", ids[0]]) == EXIT_OK
    capsys.readouterr()
    assert main(["supersede", ids[1], "--by", ids[2]]) == EXIT_OK
    assert out(capsys)["superseded_by"] == ids[2]


def test_ask_wait_returns_the_answer(inbox_db, monkeypatch, capsys):
    def answer_when_open():
        c = db.connect()
        try:
            for _ in range(50):
                rows = store.list_entries(c, states=["open"])
                if rows:
                    store.answer(c, rows[0]["id"], "a", via="web")
                    return
                time.sleep(0.1)
        finally:
            c.close()

    t = threading.Thread(target=answer_when_open)
    t.start()
    stdin(monkeypatch, {"title": "Which split?", "control": CHOICE})
    code = main(["ask", *ASKER, "--wait", "--timeout", "10"])
    t.join()
    assert code == EXIT_OK
    assert out(capsys)["value"] == "a"


def test_wait_timeout_exit_code(inbox_db, monkeypatch, capsys):
    stdin(monkeypatch, {"title": "q", "control": CHOICE})
    main(["ask", *ASKER])
    eid = out(capsys)["entry"]
    assert main(["wait", eid, "--timeout", "1"]) == EXIT_TIMEOUT
    assert out(capsys)["event"] == "timeout"


def test_ask_and_post_print_the_entry_link(inbox_db, monkeypatch, capsys):
    monkeypatch.setenv("INBOX_UI_ORIGIN", "https://inbox.example:8444/")
    stdin(monkeypatch, {"title": "t", "control": CHOICE})
    assert main(["ask", "--engine", "claude", "--session-id", "s-1"]) == EXIT_OK
    asked = out(capsys)
    assert asked["url"] == f"https://inbox.example:8444/e/{asked['entry']}"
    stdin(monkeypatch, {"title": "report"})
    assert main(["post", "--script", "nightly"]) == EXIT_OK
    posted = out(capsys)
    assert posted["url"] == f"https://inbox.example:8444/e/{posted['entry']}"


def test_the_link_falls_back_to_localhost_without_installed_origin(monkeypatch, tmp_path):
    from agent_inbox import links

    monkeypatch.delenv("INBOX_UI_ORIGIN", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert links.entry_url("ib-abcd") == "http://127.0.0.1:8797/e/ib-abcd"


def test_ask_with_a_script_needs_no_session(inbox_db, monkeypatch, capsys):
    stdin(monkeypatch, {"title": "t", "control": CHOICE, "topic": "tp-fixture"})
    assert main(["ask", "--script", "autopilot"]) == EXIT_OK
    eid = out(capsys)["entry"]
    assert main(["get", eid]) == EXIT_OK and out(capsys)["asker"]["script"] == "autopilot"


def test_cli_other_answer_needs_a_comment(inbox_db, monkeypatch, capsys):
    stdin(monkeypatch, {"title": "Which split?", "control": CHOICE})
    assert main(["ask", *ASKER]) == EXIT_OK
    eid = out(capsys)["entry"]
    assert main(["answer", eid, "--value", "other"]) == EXIT_USAGE
    assert "other needs a comment" in capsys.readouterr().err
    assert main(["answer", eid, "--value", "other", "--comment", "because this"]) == EXIT_OK
    assert out(capsys)["value"] == "other"
    assert main(["get", eid]) == EXIT_OK
    assert out(capsys)["answer"]["comment"] == "because this"



@pytest.mark.parametrize("command", ["ask", "post"])
@pytest.mark.parametrize(("attendance", "run", "expected"), [
    (None, False, None), ("unexpected", False, None), ("1", False, True),
    ("0", False, False), ("1", True, False),
])
def test_asker_attendance(inbox_db, monkeypatch, capsys, tmp_path, command, attendance, run, expected):
    monkeypatch.delenv("ANA_RUN_DIR", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ATTENDED", raising=False)
    if attendance is not None:
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", attendance)
    if run:
        monkeypatch.setenv("ANA_RUN_DIR", str(tmp_path))
    stdin(monkeypatch, {"title": "t", **({"control": CHOICE, "topic": "tp-fixture"} if command == "ask" else {})})
    assert main([command, "--script", "autopilot"]) == EXIT_OK
    eid = out(capsys)["entry"]
    assert main(["get", eid]) == EXIT_OK
    assert out(capsys)["asker"]["attended"] is expected


@pytest.mark.parametrize("command", ["ask", "post"])
@pytest.mark.parametrize("explicit", [False, True])
def test_ana_asker_identity(conn, monkeypatch, capsys, tmp_path, command, explicit):
    run = tmp_path / "sample-run"
    run.mkdir()
    (run / "meta.json").write_text(json.dumps({
        "taken": ["0042"], "items": ["0041", "0042"], "engine": "codex",
    }))
    monkeypatch.setenv("ANA_RUN_DIR", str(run))
    monkeypatch.setenv("ANA_AGENT", "worker")
    monkeypatch.setenv("ANA_PROJECT", "sample-project")
    monkeypatch.setenv("ANA_SESSION_ID", "ana-session")
    monkeypatch.setenv("CODEX_THREAD_ID", "codex-thread")
    flags = ["--agent", "reviewer", "--item", "0043"] if explicit else []
    stdin(monkeypatch, {"title": "t", **({"control": CHOICE, "topic": "tp-fixture"} if command == "ask" else {})})
    assert main([command, "--script", "autopilot", *flags]) == EXIT_OK
    eid = out(capsys)["entry"]
    assert main(["get", eid]) == EXIT_OK
    asker = out(capsys)["asker"]
    assert asker["engine"] == "codex"
    assert asker["agent"] == ("reviewer" if explicit else "worker")
    assert asker["item"] == ("0043" if explicit else "0042")
    assert asker["agent_project"] == "sample-project"
    assert asker["run"] == "sample-run"
    assert asker["ana_session_id"] == "ana-session"
    assert asker["origin_session_id"] == "codex-thread"
    assert asker["session_id"] is None
    if command == "ask":
        monkeypatch.setattr(dispatch, "start_wake", lambda *args: pytest.fail("unexpected wake"))
        assert main(["answer", eid, "--value", "a", "--via", "web"]) == EXIT_OK
        assert dispatch.dispatch_entry(conn, eid) is None


def test_autopilot_derives_source_from_ana_issue(inbox_db, monkeypatch, capsys, tmp_path):
    issues = tmp_path / ".ana" / "issues"
    issues.mkdir(parents=True)
    (issues / "0042-fixture.md").write_text('---\nid: "0042"\ntitle: "Review: options"\n---\n')
    monkeypatch.setenv("ANA_ROOT", str(tmp_path))
    monkeypatch.setenv("ANA_PROJECT", "source-fixture")
    stdin(monkeypatch, {"title": "Which option?", "control": CHOICE})
    assert main(["ask", "--script", "autopilot", "--item", "0042"]) == EXIT_OK
    eid = out(capsys)["entry"]
    assert main(["get", eid]) == EXIT_OK
    assert out(capsys)["source"] == {
        "kind": "ana-issue", "project": "source-fixture", "id": "0042", "title": "Review: options",
    }


@pytest.mark.parametrize("source, shown", [
    ({"url": "https://example.com/report"}, {"kind": "legacy", "id": "https://example.com/report", "url": "https://example.com/report"}),
    ({"kind": "report", "ref": "nightly", "url": "https://example.com/r"}, {"kind": "legacy", "id": "nightly", "url": "https://example.com/r"}),
])
def test_post_with_an_earlier_source_is_stored_and_shown(source, shown, inbox_db, monkeypatch, capsys):
    stdin(monkeypatch, {"title": "Nightly run done", "source": source})
    assert main(["post", "--script", "autopilot"]) == EXIT_OK
    eid = out(capsys)["entry"]
    with db.connect() as conn:
        stored = conn.execute("SELECT source FROM entries WHERE id = %s", (eid,)).fetchone()
    assert stored["source"] == source
    assert main(["get", eid]) == EXIT_OK
    got = out(capsys)["source"]
    assert {key: got.get(key) for key in shown} == shown


WARNED = "warning: inbox clarity: media_not_placed: "
BLOBS = {
    ".png": b"\x89PNG\r\n\x1a\n" + b"\x00" * 32, ".mp4": b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16,
    ".mp3": b"ID3\x04\x00" + b"\x01" * 32, ".md": b"# notes\n",
}


@pytest.mark.parametrize("verb", ["ask", "post"])
def test_send_names_each_file_nothing_places(verb, inbox_db, tmp_path, monkeypatch, capsys):
    """agent-tools 0191 R-4: stored either way, with a warning so the asker can place it."""
    paths = [tmp_path / name for name in ("after.png", "clip.mp4", "notes.md", "placed.png", "take.mp3")]
    for path in paths:
        path.write_bytes(BLOBS[path.suffix])
    flags = [flag for path in paths for flag in ("--attach", str(path))]
    request = {"title": "Which row is clearer?", "digest": "![The row](artifact:placed.png)"}
    request |= {"control": CHOICE} if verb == "ask" else {}
    stdin(monkeypatch, request)
    assert main([verb, *ASKER, *flags]) == EXIT_OK
    result = capsys.readouterr()
    # A text file is something to open, not something to look at, so it needs no place.
    line = next(line for line in result.err.splitlines() if line.startswith(WARNED))
    assert line.startswith(f"{WARNED}after.png, clip.mp4, take.mp3 (") and "![caption](artifact:after.png)" in line
    assert main(["get", json.loads(result.out)["entry"]]) == EXIT_OK
    assert len(out(capsys)["artifacts"]) == 5
    # Placed by the text, by the html page, or in the fold: no warning.
    request["digest"] += "\n\n![After](artifact:after.png)"
    request["detail"] = "![Take](artifact:take.mp3)"
    request["html"] = '<video src="artifact:clip.mp4"></video>'
    stdin(monkeypatch, request)
    assert main([verb, *ASKER, *flags]) == EXIT_OK
    assert WARNED not in capsys.readouterr().err


def test_send_asks_for_a_place_for_a_player_only_when_there_is_a_page(inbox_db, monkeypatch, capsys):
    """With no page the player shows above the answer by itself, and a drawing in the text is only a link to it."""
    request = {"title": "Which row is clearer?", "control": CHOICE}
    embed = ["--embed", "demo=https://youtu.be/dQw4w9WgXcQ"]
    for html, warned in ((None, False), ("<p>Rows</p>", True), ("<p>Rows</p>{{artifact:demo}}", False)):
        stdin(monkeypatch, request | ({"html": html} if html else {}))
        assert main(["ask", *ASKER, *embed]) == EXIT_OK
        lines = [line for line in capsys.readouterr().err.splitlines() if line.startswith(WARNED)]
        assert len(lines) == warned
        assert not warned or "{{artifact:demo}}" in lines[0] and "![" not in lines[0]


def test_update_names_the_files_still_unplaced(inbox_db, tmp_path, monkeypatch, capsys):
    shot = tmp_path / "row.png"
    shot.write_bytes(BLOBS[".png"])
    stdin(monkeypatch, {"title": "Which row is clearer?", "control": CHOICE})
    assert main(["ask", *ASKER]) == EXIT_OK
    eid = json.loads(capsys.readouterr().out)["entry"]
    assert main(["update", eid, "--attach", str(shot)]) == EXIT_OK
    assert f"{WARNED}row.png (" in capsys.readouterr().err
    # The stored file counts with the new text.
    stdin(monkeypatch, {"digest": "![The row](artifact:row.png)"})
    assert main(["update", eid]) == EXIT_OK
    assert WARNED not in capsys.readouterr().err
    # And the stored text with a new file.
    assert main(["update", eid, "--attach", f"row.png={shot}"]) == EXIT_OK
    assert WARNED not in capsys.readouterr().err
    stdin(monkeypatch, {"digest": "The row wraps."})
    assert main(["update", eid]) == EXIT_OK
    assert f"{WARNED}row.png (" in capsys.readouterr().err


def test_get_field_single_multiple_dotted_and_errors(inbox_db, monkeypatch, capsys):
    stdin(
        monkeypatch,
        {
            "title": "Which split?",
            "detail": "line one\nline two",
            "control": CHOICE,
            "topic": "tp-fixture",
        },
    )
    assert main(["ask", "--script", "autopilot", "--agent", "worker", "--item", "0215"]) == EXIT_OK
    eid = out(capsys)["entry"]

    # Unanswered: answer.value is missing under a known top-level key -> empty line, exit 0.
    assert main(["get", eid, "--field", "answer.value"]) == EXIT_OK
    res = capsys.readouterr()
    assert res.out == "\n"
    assert res.err == ""

    # Missing nested key under a non-null dict -> empty line, exit 0.
    assert main(["get", eid, "--field", "asker.missing_key"]) == EXIT_OK
    assert capsys.readouterr().out == "\n"

    # Answer the question, then check single raw, dotted, non-string compact JSON, and multiple fields.
    assert main(["answer", eid, "--value", "b", "--comment", "looks good", "--via", "web"]) == EXIT_OK
    capsys.readouterr()

    assert main(["get", eid, "--field", "state"]) == EXIT_OK
    assert capsys.readouterr().out == "answered\n"

    assert main(["get", eid, "--field", "detail"]) == EXIT_OK
    assert capsys.readouterr().out == "line one\nline two\n"

    assert main(["get", eid, "--field", "asker.item"]) == EXIT_OK
    assert capsys.readouterr().out == "0215\n"

    assert main(["get", eid, "--field", "control"]) == EXIT_OK
    assert capsys.readouterr().out == json.dumps(CHOICE, separators=(",", ":")) + "\n"

    assert main(["get", eid, "--field", "state,answer.value"]) == EXIT_OK
    assert capsys.readouterr().out == "state: answered\nanswer.value: b\n"

    # Repeatable --field preserves requested order and keeps newline values on one line as JSON.
    assert main(["get", eid, "--field", "answer.comment", "--field", "detail,state"]) == EXIT_OK
    assert capsys.readouterr().out == (
        'answer.comment: looks good\ndetail: "line one\\nline two"\nstate: answered\n'
    )

    # Unknown top-level key -> exit 2, lists entry's top-level keys, nothing on stdout.
    assert main(["get", eid, "--field", "state,nosuchkey"]) == EXIT_NOT_FOUND
    res = capsys.readouterr()
    assert res.out == ""
    assert "nosuchkey" in res.err
    assert "state" in res.err and "title" in res.err and "answer" in res.err

    # Empty or malformed field path -> exit 1 (usage error).
    assert main(["get", eid, "--field", ""]) == EXIT_USAGE
    assert main(["get", eid, "--field", "answer..value"]) == EXIT_USAGE
    capsys.readouterr()


def test_get_without_field_prints_hint_on_stderr_unless_silenced(inbox_db, monkeypatch, capsys):
    stdin(monkeypatch, {"title": "Which split?", "control": CHOICE})
    assert main(["ask", *ASKER]) == EXIT_OK
    eid = out(capsys)["entry"]

    monkeypatch.delenv("AGENT_INBOX_NO_HINT", raising=False)
    assert main(["get", eid]) == EXIT_OK
    res = capsys.readouterr()
    got = json.loads(res.out)
    assert got["id"] == eid
    assert "--field" in res.err

    monkeypatch.setenv("AGENT_INBOX_NO_HINT", "1")
    assert main(["get", eid]) == EXIT_OK
    res2 = capsys.readouterr()
    assert json.loads(res2.out) == got
    assert res2.err == ""


def test_get_help_describes_field_and_common_paths(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["get", "--help"])
    assert exc.value.code == EXIT_OK
    help_text = capsys.readouterr().out
    assert "--field" in help_text
    for path in ("state", "answer.value", "answer.comment", "title", "detail", "asker.item"):
        assert path in help_text


def test_list_filters_by_item_and_agent(inbox_db, monkeypatch, capsys):
    # Entry 1: asker.item=0209, asker.agent=tool-scout, kind=ask
    stdin(monkeypatch, {"title": "From tool-scout?", "control": CHOICE, "topic": "tp-fixture"})
    assert main(["ask", "--script", "autopilot", "--agent", "tool-scout", "--item", "0209"]) == EXIT_OK
    e1 = out(capsys)["entry"]

    # Entry 2: source.id=0209 (asker.item None), asker.agent=worker, kind=post
    stdin(
        monkeypatch,
        {
            "title": "Post for 0209",
            "source": {"kind": "ana-issue", "project": "agent-tools", "id": "0209", "title": "Proposals"},
        },
    )
    assert main(["post", "--script", "autopilot", "--agent", "worker"]) == EXIT_OK
    e2 = out(capsys)["entry"]

    # Entry 3: asker.item=0215, asker.agent=worker, kind=ask
    stdin(monkeypatch, {"title": "From worker?", "control": CHOICE, "topic": "tp-fixture"})
    assert main(["ask", "--script", "autopilot", "--agent", "worker", "--item", "0215"]) == EXIT_OK
    e3 = out(capsys)["entry"]

    assert main(["list", "--item", "0209", "--json"]) == EXIT_OK
    assert {e["id"] for e in out(capsys)} == {e1, e2}

    assert main(["list", "--agent", "tool-scout", "--json"]) == EXIT_OK
    assert [e["id"] for e in out(capsys)] == [e1]

    assert main(["list", "--agent", "worker", "--json"]) == EXIT_OK
    assert {e["id"] for e in out(capsys)} == {e2, e3}

    # Combine --item, --agent, and existing filters.
    assert main(["list", "--item", "0209", "--agent", "worker", "--kind", "post", "--json"]) == EXIT_OK
    assert [e["id"] for e in out(capsys)] == [e2]

    # Non-json table mode works with the new filters too.
    assert main(["list", "--item", "0215", "--agent", "worker"]) == EXIT_OK
    assert e3 in capsys.readouterr().out
