"""A change under review (agent-tools 0177): the change field, its header, the diff page and line comments."""
import base64
import html
import json
import re
import subprocess
from urllib.parse import urlencode

import pytest

from agent_inbox import artifacts, changes, store
from agent_inbox.errors import ValidationError
from agent_inbox.validate import validate_request
from agent_inbox.web import make_server
from change_fixture import NEW_SENTENCE, OLD_SENTENCE, SENTENCES, git, make_change
from test_web import _get, _post, http  # noqa: F401  (http is a fixture)

APPROVE = {"type": "approve"}


@pytest.fixture
def fx(tmp_path):
    return make_change(tmp_path)


def _ask(conn, change: dict, **extra) -> dict:
    req = validate_request(
        {"title": "Approve the 0150 change?", "summary": "Review the branch.", "control": APPROVE, "change": change, **extra},
        "ask",
    )
    return store.create_entry(conn, "ask", req, engine="claude", session_id="s-1")


def _post_report(conn, change: dict, **extra) -> dict:
    req = validate_request({"title": "0150 finished", "summary": "Done.", "change": change, **extra}, "post")
    return store.create_entry(conn, "post", req, engine="claude", session_id="s-1")


def _numstat(fx) -> tuple[int, int]:
    out = git(fx.repo, "diff", "--numstat", f"main...{fx.c2}")
    rows = [line.split("\t") for line in out.splitlines()]
    return sum(int(r[0]) for r in rows), sum(int(r[1]) for r in rows)


# E-1 (R-1, R-8)
def test_change_field_is_checked_before_git_sees_it(conn, fx, monkeypatch, tmp_path):
    calls: list[list[str]] = []
    real = changes._run

    def spy(repo, *args):
        calls.append([repo, *args])
        return real(repo, *args)

    monkeypatch.setattr(changes, "_run", spy)
    entry = _ask(conn, fx.field())
    assert entry["change"]["head"] == fx.c2 and entry["change"]["repo"] == str(fx.repo)

    outside = f"{fx.repo}/../.."
    for over, field in (
        ({"repo": "/etc"}, "change.repo"),
        ({"repo": outside}, "change.repo"),
        ({"head": "--output=/tmp/x"}, "change.head"),
        ({"head": "deadbeef"}, "change.head"),
    ):
        calls.clear()
        with pytest.raises(ValidationError) as err:
            _ask(conn, fx.field(**over))
        assert field in str(err.value), (over, err.value)
        ran = [" ".join(c) for c in calls]
        if "repo" in over:
            assert not calls, ran
        elif over["head"].startswith("-"):
            assert not any("--output" in c for c in ran), ran
        else:
            # The only way to know deadbeef is not a commit is to ask: one rev-parse, nothing else.
            assert [c for c in calls if "deadbeef" in " ".join(c)] == [
                [str(fx.repo), "rev-parse", "--verify", "--quiet", "--end-of-options", "deadbeef^{commit}"]
            ], ran
    assert not (tmp_path / "x").exists()


def test_unknown_keys_and_ranges_are_refused(conn, fx):
    for raw, field in (
        ({**fx.field(), "diff": "x"}, "change takes"),
        (fx.field(base="main..tn/x"), "change.base"),
        (fx.field(branch="-x"), "change.branch"),
        (fx.field(item={"id": "1", "title": "t", "url": "javascript:alert(1)"}), "change.item.url"),
    ):
        with pytest.raises(ValidationError) as err:
            _ask(conn, raw)
        assert field in str(err.value)


# E-2 (R-2)
def test_entry_page_shows_the_change_header(conn, http, fx):
    entry = _ask(conn, fx.field())
    status, body = _get(http, f"/e/{entry['id']}")
    assert status == 200
    header = re.search(r'<section class="chg".*?</section>', body, re.S).group(0)
    text = html.unescape(re.sub(r"<[^>]+>", "", header))
    assert '<a href="https://ana.home/#/issues/demo/0150"' in header
    assert "0150 · Images read as part of the page" in text and "filed 2026-12-15" in text
    assert "tn/x → main" in text
    assert str(fx.worktree) in text
    assert f'href="cursor://file{fx.worktree}"' in header
    added, removed = _numstat(fx)
    assert f"2 commits · 2 files · +{added} \u2212{removed}" in text
    assert f'href="/e/{entry["id"]}/change"' in header
    # Before the summary, after the chip line.
    assert body.index('class="chg"') < body.index('class="md sum"')
    assert body.index('class="meta sub"') < body.index('class="chg"')


def test_open_button_follows_the_ide_setting(conn, http, fx, monkeypatch):
    monkeypatch.setenv("INBOX_IDE", "vscode")
    entry = _ask(conn, fx.field())
    _, body = _get(http, f"/e/{entry['id']}")
    assert f'href="vscode://file{fx.worktree}">Open in VS Code' in body


# E-3 (R-3)
def test_diff_page_lists_commits_and_files(conn, http, fx):
    entry = _ask(conn, fx.field())
    status, body = _get(http, f"/e/{entry['id']}/change")
    assert status == 200
    commits = re.search(r'<ol class="chg-commits">.*?</ol>', body, re.S).group(0)
    assert commits.index(fx.c2[:7]) < commits.index(fx.c1[:7])
    assert fx.m2[:7] not in commits
    files = re.search(r'<ul class="chg-files">.*?</ul>', body, re.S).group(0)
    assert "a.py" in files and "b.md" in files

    status, one = _get(http, f"/e/{entry['id']}/change?commit={fx.c1}")
    assert status == 200
    shown = re.findall(r'data-new-path="([^"]*)"', one)
    assert shown == ["a.py"]

    status, _ = _get(http, f"/e/{entry['id']}/change?commit={fx.m2}")
    assert status == 404
    status, _ = _get(http, f"/e/{entry['id']}/change?commit=--output=x")
    assert status == 404


# E-4 (R-4)
def test_diff_markup_numbers_signs_folds_and_word_marks(conn, http, fx):
    entry = _ask(conn, fx.field())
    _, body = _get(http, f"/e/{entry['id']}/change")
    a = re.search(r'<details class="df" id="f-1".*?</details>', body, re.S).group(0)
    assert 'data-new-path="a.py"' in a
    removed = re.search(r'<tr class="ln del" data-old="5">(.*?)</tr>', a, re.S).group(1)
    assert 'data-line="5"' in removed and '<td class="sg">\u2212</td>' in removed
    added = re.search(r'<tr class="ln add" data-new="5">(.*?)</tr>', a, re.S).group(1)
    assert '<td class="sg">+</td>' in added
    context = re.search(r'<tr class="ln ctx" data-old="7" data-new="7">', a)
    assert context
    # Lines 6 to 29 are unchanged: 24 lines, three kept next to each change, 18 folded.
    assert "Show 18 unchanged lines" in a
    fold = re.search(r'<tbody id="(fold-[^"]+)" hidden>(.*?)</tbody>', a, re.S)
    folded = re.findall(r'data-new="(\d+)"', fold.group(2))
    assert folded == [str(n) for n in range(9, 27)]
    # Lines 31 to 40 run to the end of the file: three kept after line 30, seven folded.
    assert "Show 7 unchanged lines" in a

    b = re.search(r'<details class="df" id="f-2".*?</details>', body, re.S).group(0)
    # Prose wraps (one paragraph is one line); code keeps its spacing and scrolls sideways.
    assert '<table class="dt prose">' in b and '<table class="dt">' in a
    old = re.search(r'<tr class="ln del"[^>]*>.*?<td class="tx">(.*?)</td></tr>', b, re.S).group(1)
    new = re.search(r'<tr class="ln add"[^>]*>.*?<td class="tx">(.*?)</td></tr>', b, re.S).group(1)
    dels = [html.unescape(x) for x in re.findall(r"<del>(.*?)</del>", old)]
    inss = [html.unescape(x) for x in re.findall(r"<ins>(.*?)</ins>", new)]
    assert dels and inss
    assert all(x in OLD_SENTENCE for x in dels) and all(x in NEW_SENTENCE for x in inss)
    for sentence in SENTENCES[:3] + SENTENCES[4:]:
        assert sentence in html.unescape(re.sub(r"</?(del|ins)>", "", old))
        assert sentence not in "".join(dels) and sentence not in "".join(inss)


def test_renamed_binary_and_deleted_files(conn, http, fx):
    git(fx.worktree, "mv", "a.py", "renamed.py")
    (fx.worktree / "img.bin").write_bytes(bytes(range(256)))
    git(fx.worktree, "rm", "-q", "b.md")
    git(fx.worktree, "add", ".")
    git(fx.worktree, "commit", "-q", "-m", "C3: rename, binary, delete")
    head = git(fx.worktree, "rev-parse", "HEAD")
    entry = _ask(conn, fx.field(head=head))
    _, body = _get(http, f"/e/{entry['id']}/change?commit={head}")
    assert "a.py → renamed.py" in html.unescape(body)
    assert "Binary file, not shown" in body
    deleted = re.search(r'<details class="df"[^>]*data-old-path="b.md"[^>]*>.*?</details>', body, re.S).group(0)
    assert "(deleted)" in deleted and 'class="ln add"' not in deleted


def test_page_never_names_files_outside_the_diff(conn, http, fx):
    (fx.repo / "secret.txt").write_text("not in any commit\n")
    entry = _ask(conn, fx.field())
    _, body = _get(http, f"/e/{entry['id']}/change")
    assert "not in any commit" not in body and "c.txt" not in body


# R-5 (store side)
def test_comment_drafts_are_kept_and_answered_with(conn, fx):
    entry = _ask(conn, fx.field())
    saved = store.save_comment(
        conn, entry["id"], path="a.py", side="new", start="7", end="5", commit=fx.c2, text="why this?",
    )
    assert [(c["path"], c["side"], c["start"], c["end"], c["commit"], c["whole"]) for c in saved] == [
        ("a.py", "new", 5, 7, fx.c2, True)
    ]
    for bad in (
        {"path": "c.txt"}, {"side": "both"}, {"commit": fx.m2}, {"text": "  "}, {"start": "0"},
    ):
        args = {"path": "a.py", "side": "new", "start": 1, "end": 1, "commit": fx.c2, "text": "x", **bad}
        with pytest.raises(ValidationError):
            store.save_comment(conn, entry["id"], **args)
    one = store.save_comment(conn, entry["id"], path="a.py", side="old", start=30, end=30, commit=fx.c1, text="old side")
    assert any(c["commit"] == fx.c1 and not c["whole"] for c in one)
    edited = store.save_comment(
        conn, entry["id"], comment_id=saved[0]["id"], path="a.py", side="new", start=5, end=7, commit=fx.c2,
        text="why this, really?",
    )
    assert [c["text"] for c in edited if c["id"] == saved[0]["id"]] == ["why this, really?"]
    on_c1 = next(c for c in one if c["commit"] == fx.c1)
    left = store.delete_comment(conn, entry["id"], on_c1["id"])
    assert len(left) == 1

    result = store.answer(conn, entry["id"], "revise", via="web")
    assert result["value"] == "revise" and result["comment"] is None
    assert result["comments"] == [
        {"path": "a.py", "side": "new", "start": 5, "end": 7, "commit": fx.c2, "text": "why this, really?"}
    ]
    assert store.get_entry(conn, entry["id"])["answer"]["comments"] == result["comments"]
    with pytest.raises(Exception):
        store.save_comment(conn, entry["id"], path="a.py", side="new", start=1, end=1, commit=fx.c2, text="late")


def test_revise_without_comments_still_needs_a_note(conn, fx):
    entry = _ask(conn, fx.field())
    with pytest.raises(ValidationError):
        store.answer(conn, entry["id"], "revise", via="web")


def test_answer_message_names_each_line_comment(conn, fx):
    from agent_inbox.dispatch import render_message
    entry = _ask(conn, fx.field())
    store.save_comment(conn, entry["id"], path="a.py", side="new", start=5, end=7, commit=fx.c2, text="why this?")
    result = store.answer(conn, entry["id"], "revise", via="web")
    message = render_message(store.get_entry(conn, entry["id"]), {"event": "answer", **result})
    assert f"Line comment a.py:5-7 (new, {fx.c2[:7]}): why this?" in message


def test_comment_endpoint_saves_and_refuses(conn, http, fx):
    entry = _ask(conn, fx.field())
    body = urlencode({"action": "save", "path": "a.py", "side": "new", "start": 5, "end": 7, "commit": fx.c2, "text": "why?"})
    status, _, out = _post(http, f"/e/{entry['id']}/comments", body)
    assert status == 200 and json.loads(out)["comments"][0]["text"] == "why?"
    body = urlencode({"action": "save", "path": "../../etc/passwd", "side": "new", "start": 1, "end": 1, "commit": fx.c2, "text": "x"})
    status, _, out = _post(http, f"/e/{entry['id']}/comments", body)
    assert status == 400 and "path" in json.loads(out)["error"]
    status, _, _ = _post(http, f"/e/{entry['id']}/comments", body, headers={"Origin": "https://evil.example"})
    assert status == 403


def test_comment_on_the_latest_commit_stays_on_that_commit(conn, http, fx):
    """R-5: a comment written on the latest commit's own page is that commit's, not the whole branch."""
    entry = _ask(conn, fx.field())
    body = urlencode({
        "action": "save", "path": "b.md", "side": "new", "start": 1, "end": 1,
        "commit": fx.c2, "whole": "0", "text": "on the last commit",
    })
    status, _, out = _post(http, f"/e/{entry['id']}/comments", body)
    saved = json.loads(out)["comments"]
    assert status == 200 and saved[0]["whole"] is False and saved[0]["commit"] == fx.c2
    _, page = _get(http, f"/e/{entry['id']}/change?commit={fx.c2}")
    data = json.loads(re.search(r'id="chg-data">(.*?)</script>', page, re.S).group(1))
    assert data["whole"] is False and data["commit"] == fx.c2
    assert data["comments"][0]["whole"] is False and data["comments"][0]["commit"] == fx.c2
    _, whole_page = _get(http, f"/e/{entry['id']}/change")
    whole = json.loads(re.search(r'id="chg-data">(.*?)</script>', whole_page, re.S).group(1))
    assert whole["whole"] is True
    assert whole["comments"][0]["whole"] is False


# E-6 (R-5)
def test_approve_carries_an_empty_list_and_a_report_has_no_controls(conn, http, fx):
    entry = _ask(conn, fx.field())
    result = store.answer(conn, entry["id"], "approve", via="web")
    assert result["value"] == "approve" and result["comments"] == []

    report = _post_report(conn, fx.field())
    _, page = _get(http, f"/e/{report['id']}")
    assert 'class="chg"' in page and "View changes" in page
    assert 'value="approve"' not in page
    _, diff = _get(http, f"/e/{report['id']}/change")
    assert 'class="ln del"' in diff
    assert 'class="lno"' not in diff and 'id="chg-data"' not in diff and 'value="approve"' not in diff


def test_a_question_without_a_change_has_no_diff_page(conn, http):
    req = validate_request({"title": "Plain?", "control": APPROVE}, "ask")
    entry = store.create_entry(conn, "ask", req, engine="claude", session_id="s-1")
    status, _ = _get(http, f"/e/{entry['id']}/change")
    assert status == 404
    with pytest.raises(ValidationError):
        store.save_comment(conn, entry["id"], path="a.py", side="new", start=1, end=1, commit="x", text="x")


# E-7 (R-7)
def test_a_pruned_head_is_said_not_drawn(conn, http, fx):
    entry = _ask(conn, fx.field())
    git(fx.repo, "worktree", "remove", "--force", str(fx.worktree))
    git(fx.repo, "branch", "-D", "tn/x")
    git(fx.repo, "reflog", "expire", "--expire=now", "--all")
    git(fx.repo, "gc", "-q", "--prune=now")
    assert subprocess.run(["git", "-C", str(fx.repo), "cat-file", "-e", fx.c2], capture_output=True).returncode != 0
    gone = f"The commit {fx.c2[:7]} is no longer in demo, so the diff can't be shown."
    for path in (f"/e/{entry['id']}", f"/e/{entry['id']}/change"):
        status, body = _get(http, path)
        text = html.unescape(re.sub(r"<[^>]+>", "", body))
        assert status == 200 and gone in text, path
        assert "cursor://" not in body
        assert f"{fx.worktree} (removed)" in text
        assert 'class="ln ' not in body and "View changes" not in body


def test_a_branch_with_no_commits_says_so(conn, http, fx):
    entry = _ask(conn, fx.field(head=fx.base_sha))
    _, body = _get(http, f"/e/{entry['id']}/change")
    assert "No changes on this branch." in body


# E-8 (R-6)
PAGE = '<figure><img src="artifact:before.png" alt="before"></figure><figure><img src="artifact:after.png" alt="after"></figure>'


def test_picture_and_change_show_together(conn, http, fx, tmp_path):
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    )
    for name in ("before.png", "after.png"):
        (tmp_path / name).write_bytes(png)
    files = artifacts.to_items([str(tmp_path / "before.png"), str(tmp_path / "after.png")], None)
    report = store.create_entry(
        conn, "post", validate_request({"title": "0150 finished", "html": PAGE, "change": fx.field()}, "post"),
        engine="claude", session_id="s-1", files=files,
    )
    ask = store.create_entry(
        conn, "ask", validate_request({"title": "Approve?", "html": PAGE, "control": APPROVE, "change": fx.field()}, "ask"),
        engine="claude", session_id="s-1", files=files,
    )
    for entry in (report, ask):
        _, body = _get(http, f"/e/{entry['id']}")
        assert 'class="chg"' in body and "View changes" in body and '<div class="frame">' in body
    _, body = _get(http, f"/e/{ask['id']}")
    # The picture is above the answer and not inside the fold.
    assert body.index('<div class="frame">') < body.index("<legend>Your answer</legend>")
    fold = re.search(r'<details class="entry-fold".*?</details>', body, re.S)
    assert fold is None or '<div class="frame">' not in fold.group(0)


def test_the_cli_takes_change_in_the_request_and_get_shows_the_comments(inbox_db, fx, monkeypatch, capsys):
    from test_cli import ASKER, out, stdin
    from agent_inbox import db
    from agent_inbox.cli import main
    from agent_inbox.constants import EXIT_OK, EXIT_USAGE
    stdin(monkeypatch, {"title": "Approve?", "control": APPROVE, "change": fx.field()})
    assert main(["ask", *ASKER]) == EXIT_OK
    eid = out(capsys)["entry"]
    with db.connect() as conn:
        store.save_comment(conn, eid, path="a.py", side="new", start=5, end=7, commit=fx.c2, text="why this?")
    assert main(["answer", eid, "--value", "revise"]) == EXIT_OK
    capsys.readouterr()
    assert main(["get", eid]) == EXIT_OK
    got = out(capsys)
    assert got["change"]["head"] == fx.c2
    assert got["answer"]["comments"] == [
        {"path": "a.py", "side": "new", "start": 5, "end": 7, "commit": fx.c2, "text": "why this?"}
    ]
    stdin(monkeypatch, {"title": "Done", "change": fx.field(repo="/etc")})
    assert main(["post", "--script", "nightly"]) == EXIT_USAGE
    assert "change.repo" in capsys.readouterr().err


# 0190: a change keeps its commits and diff after its branch is merged.
def _merge_branch(fx) -> str:
    """Merge tn/x into main with a merge commit, as the shipper does, then add one more commit on main."""
    git(fx.repo, "merge", "-q", "--no-ff", "-m", "Merge tn/x", "tn/x")
    merge = git(fx.repo, "rev-parse", "HEAD")
    (fx.repo / "d.txt").write_text("after the merge\n")
    git(fx.repo, "add", "d.txt")
    git(fx.repo, "commit", "-q", "-m", "M3: after the merge")
    return merge


def _report_without_fork(conn, fx) -> dict:
    """An entry as stored before 0190: its change has no fork."""
    req = validate_request({"title": "0150 finished", "summary": "Done.", "change": fx.field()}, "post")
    req["change"].pop("fork")
    return store.create_entry(conn, "post", req, engine="claude", session_id="s-1")


def test_a_new_change_keeps_the_commit_its_branch_left_from(conn, fx):
    assert changes.validate_change(fx.field())["fork"] == fx.base_sha
    entry = _post_report(conn, fx.field())
    assert entry["change"]["fork"] == fx.base_sha
    _merge_branch(fx)
    # Posted after the merge, it still finds where the branch left main.
    assert changes.validate_change(fx.field())["fork"] == fx.base_sha


def test_a_merged_branch_keeps_its_commits_and_diff(conn, http, fx):
    with_fork = _post_report(conn, fx.field())
    without_fork = _report_without_fork(conn, fx)
    assert "fork" not in without_fork["change"]
    merge = _merge_branch(fx)
    for entry in (with_fork, without_fork):
        summary = changes.summary(entry["change"])
        assert [c.sha for c in summary.commits] == [fx.c2, fx.c1], entry["change"]
        assert sorted(f.path for f in summary.files) == ["a.py", "b.md"]
        status, body = _get(http, f"/e/{entry['id']}/change")
        assert status == 200
        assert "No changes on this branch." not in body
        commits = re.search(r'<ol class="chg-commits">.*?</ol>', body, re.S).group(0)
        assert fx.c1[:7] in commits and fx.c2[:7] in commits
        assert merge[:7] not in commits and fx.m2[:7] not in commits
        files = re.search(r'<ul class="chg-files">.*?</ul>', body, re.S).group(0)
        assert "a.py" in files and "b.md" in files and "c.txt" not in files and "d.txt" not in files
        assert NEW_SENTENCE.split()[-1] in html.unescape(body)
        status, one = _get(http, f"/e/{entry['id']}/change?commit={fx.c1}")
        assert status == 200
        assert re.findall(r'data-new-path="([^"]*)"', one) == ["a.py"]


def test_a_fast_forward_keeps_the_diff_only_with_a_stored_fork(conn, http, fx):
    # A fast-forward leaves no merge commit to show where main stood. An entry made before the
    # merge has its fork and keeps its diff; one with no fork shows what it showed before 0190.
    kept = _post_report(conn, fx.field())
    old = _report_without_fork(conn, fx)
    git(fx.repo, "reset", "-q", "--hard", fx.base_sha)
    git(fx.repo, "merge", "-q", "--ff-only", "tn/x")
    assert [c.sha for c in changes.summary(kept["change"]).commits] == [fx.c2, fx.c1]
    _, body = _get(http, f"/e/{kept['id']}/change")
    assert "No changes on this branch." not in body
    _, body = _get(http, f"/e/{old['id']}/change")
    assert "No changes on this branch." in body


# 0202: the target was another item's branch, which shipped and was deleted
def _second_change(conn, fx) -> tuple[list[dict], list[str]]:
    """tn/next, two commits on top of tn/x, posted with tn/x as its target: once with its fork and once
    as stored before 0190. Then tn/x is merged into main and deleted."""
    git(fx.repo, "worktree", "remove", "--force", str(fx.worktree))
    git(fx.repo, "checkout", "-q", "-b", "tn/next", "tn/x")
    shas = []
    for name in ("e.txt", "f.txt"):
        (fx.repo / name).write_text(f"{name}\n")
        git(fx.repo, "add", name)
        git(fx.repo, "commit", "-q", "-m", f"Add {name}")
        shas.append(git(fx.repo, "rev-parse", "HEAD"))
    git(fx.repo, "checkout", "-q", "main")
    change = fx.field(branch="tn/next", base="tn/x", head=shas[-1])
    old = validate_request({"title": "0151 finished", "summary": "Done.", "change": change}, "post")
    old["change"].pop("fork")
    entries = [_post_report(conn, change), store.create_entry(conn, "post", old, engine="claude", session_id="s-1")]
    _merge_branch(fx)
    git(fx.repo, "branch", "-q", "-D", "tn/x")
    return entries, shas


def _reads_against_main(http, entry: dict, shas: list[str]) -> None:
    summary = changes.summary(entry["change"])
    assert [c.sha for c in summary.commits] == shas[::-1], entry["change"]
    assert [f.path for f in summary.files] == ["e.txt", "f.txt"]
    for path in (f"/e/{entry['id']}", f"/e/{entry['id']}/change"):
        status, body = _get(http, path)
        assert status == 200 and "<code>tn/next</code> → <code>main</code>" in body, path
        assert "2 commits · 2 files" in body and "notice warn chg-gone" not in body and "<code>tn/x<" not in body, path
    assert "since <code>main</code>" in body
    assert re.findall(r'data-new-path="([^"]*)"', body) == ["e.txt", "f.txt"]
    status, one = _get(http, f"/e/{entry['id']}/change?commit={shas[0]}")
    assert status == 200 and re.findall(r'data-new-path="([^"]*)"', one) == ["e.txt"]


def test_a_deleted_target_gives_way_to_the_default_branch(conn, http, fx):
    entries, shas = _second_change(conn, fx)
    for entry in entries:
        _reads_against_main(http, entry, shas)
    # The same after it is merged into main too, and its own branch is deleted.
    git(fx.repo, "merge", "-q", "--no-ff", "-m", "Merge tn/next", "tn/next")
    git(fx.repo, "branch", "-q", "-D", "tn/next")
    for entry in entries:
        _reads_against_main(http, entry, shas)


def test_the_default_branch_is_the_one_origin_names(conn, http, fx):
    entries, shas = _second_change(conn, fx)
    git(fx.repo, "branch", "-q", "-m", "main", "trunk")
    git(fx.repo, "update-ref", "refs/remotes/origin/trunk", "trunk")
    git(fx.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
    for entry in entries:
        assert [c.sha for c in changes.summary(entry["change"]).commits] == shas[::-1]
        assert "→ <code>trunk</code>" in _get(http, f"/e/{entry['id']}")[1]


def test_no_target_and_no_default_branch_is_said_not_drawn(conn, http, fx):
    (kept, old), shas = _second_change(conn, fx)
    git(fx.repo, "branch", "-q", "-m", "main", "trunk")
    _, body = _get(http, f"/e/{old['id']}/change")
    text = html.unescape(re.sub(r"<[^>]+>", "", body))
    assert "The target tn/x is no longer in demo, so the diff can't be shown." in text
    # The stored fork is enough to draw it, and the target keeps the name it was posted with.
    assert [c.sha for c in changes.summary(kept["change"]).commits] == shas[::-1]
    assert "<code>tn/next</code> → <code>tn/x</code>" in _get(http, f"/e/{kept['id']}")[1]
