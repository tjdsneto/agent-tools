"""A change under review (agent-tools 0177): the change field, its header, the diff page and line comments."""
import base64
import html
import json
import re
import subprocess
from urllib.parse import urlencode

import pytest

from agent_inbox import artifacts, change_view, changes, store
from agent_inbox.errors import ValidationError
from agent_inbox.validate import validate_request
from agent_inbox.web import make_server
from change_fixture import NEW_SENTENCE, OLD_SENTENCE, SENTENCES, git, make_change
from limits import PATIENCE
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
    # The Changes tab, not a button in the header, leads to the diff (0194).
    assert "View changes" not in body and "/change" not in header
    assert f'<a href="/e/{entry["id"]}/change">Changes <span class="etab-n">2</span></a>' in body
    # Before the summary, after the chip line and the tabs.
    assert body.index('class="chg"') < body.index('class="md sum"')
    assert body.index('class="meta sub"') < body.index('class="etabs"') < body.index('class="chg"')


def test_open_button_follows_the_ide_setting(conn, http, fx, monkeypatch):
    monkeypatch.setenv("INBOX_IDE", "vscode")
    entry = _ask(conn, fx.field())
    _, body = _get(http, f"/e/{entry['id']}")
    assert f'href="vscode://file{fx.worktree}">Open in VS Code' in body


# E-3 (R-3)
def test_commits_tab_lists_each_commit_with_its_size(conn, http, fx):
    entry = _ask(conn, fx.field())
    eid = entry["id"]
    status, body = _get(http, f"/e/{eid}/commits")
    assert status == 200
    assert "2 commits on <code>tn/x</code> since <code>main</code>" in body
    commits = re.search(r'<ol class="chg-commits crows">.*?</ol>', body, re.S).group(0)
    rows = re.findall(r'<li><a class="crow" href="([^"]+)"><code>(\w+)</code><span class="crow-s">([^<]*)</span>'
                      r'<span class="crow-m">(.*?)</span></a></li>', commits, re.S)
    # Newest first; a commit on main only is not one of the change's.
    assert [(href, short, subject) for href, short, subject, _ in rows] == [
        (f"/e/{eid}/change?commit={fx.c2}", fx.c2[:7], "C2: change one sentence in b.md"),
        (f"/e/{eid}/change?commit={fx.c1}", fx.c1[:7], "C1: change a.py lines 5 and 30"),
    ]
    assert fx.m2[:7] not in body
    sizes = [re.sub(r"<[^>]+>", "", html.unescape(meta)).split(" · ")[:2] for *_, meta in rows]
    assert sizes == [["+1 \u22121", "1 file"], ["+2 \u22122", "1 file"]]
    # The Changes tab shows the diff at once: the files, no commit list.
    _, diff = _get(http, f"/e/{eid}/change")
    assert "chg-commits" not in re.sub(r"<style>.*?</style>", "", diff, flags=re.S)
    files = re.search(r'<ul class="chg-files">.*?</ul>', diff, re.S).group(0)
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
    assert '<table class="dt uni prose">' in b and '<table class="dt uni">' in a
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


# 0193: the side-by-side view and the file tree
def _halves(row: str) -> tuple:
    """(old kind, old number, new kind, new number) of one side-by-side row; 'nil' where a side has no line."""
    out = []
    for side in ("o", "n"):
        kind, number = re.search(rf'<td class="no {side} (\w+)">(?:<button[^>]*>)?(\d*)(?:</button>)?</td>', row).groups()
        out += [kind, int(number) if number else None]
    return tuple(out)


def test_split_rows_face_removed_lines_with_the_added_lines_after_them():
    L = changes.Line
    lines = [
        L("ctx", 1, 1, "one"),
        L("del", 2, None, "two"), L("del", 3, None, "three"), L("add", None, 2, "TWO"),
        L("ctx", 4, 3, "four"),
        L("add", None, 4, "only new"),
        L("ctx", 5, 5, "five"),
        L("add", None, 6, "x"), L("del", 6, None, "y"), L("add", None, 7, "z"),
        L("ctx", 7, 8, "seven"),
        L("del", 8, None, "only old"),
    ]
    rows = change_view.split_rows(lines, commenting=False)
    assert [_halves(r) for r in rows] == [
        ("ctx", 1, "ctx", 1),
        ("del", 2, "add", 2),
        ("del", 3, "nil", None),
        ("ctx", 4, "ctx", 3),
        ("nil", None, "add", 4),
        ("ctx", 5, "ctx", 5),
        ("nil", None, "add", 6),
        ("del", 6, "add", 7),
        ("ctx", 7, "ctx", 8),
        ("del", 8, "nil", None),
    ]
    assert '<tr class="ln sp" data-old="2" data-new="2">' in rows[1]
    assert '<tr class="ln sp" data-old="3">' in rows[2] and '<tr class="ln sp" data-new="4">' in rows[4]
    # With comments on, each side's number is its own button.
    paired = change_view.split_rows(lines, commenting=True)[1]
    assert re.search(r'<td class="no o del"><button[^>]*data-side="old" data-line="2"', paired)
    assert re.search(r'<td class="no n add"><button[^>]*data-side="new" data-line="2"', paired)


def _get_cookies(http, path, cookie=None):
    from http.client import HTTPConnection
    conn = HTTPConnection(http[0], http[1], timeout=PATIENCE)
    conn.request("GET", path, headers={"Cookie": cookie} if cookie else {})
    resp = conn.getresponse()
    return resp.status, resp.headers.get_all("Set-Cookie") or [], resp.read().decode()


# 0194: the diff is the entry's Changes tab
def _shell(body: str) -> dict:
    """The parts both tabs share, and which tab is current."""
    return {
        "bar": re.search(r'<header class="bar">.*?</header>', body, re.S).group(0),
        "title": re.search(r'<h1 class="title">(.*?)</h1>', body, re.S).group(1),
        "pane": '<nav class="pane" id="inbox-pane"' in body,
        "current": re.findall(r'<nav class="etabs" aria-label="Entry views">.*?</nav>', body, re.S),
        "body": re.search(r'<body( class="[^"]*")', body).group(1),
    }


def test_entry_and_changes_tabs_share_the_page(conn, http, fx):
    entry = _ask(conn, fx.field())
    _, page = _get(http, f"/e/{entry['id']}")
    _, diff = _get(http, f"/e/{entry['id']}/change")
    a, b = _shell(page), _shell(diff)
    assert a["bar"] == b["bar"] and a["title"] == b["title"] == "Approve the 0150 change?"
    assert a["pane"] and b["pane"]
    assert 'aria-current="page">Entry</a>' in a["current"][0] and 'aria-current="page">Changes' in b["current"][0]
    assert a["body"] == ' class="entry split"' and b["body"] == ' class="entry split chg-tab pane-collapsed"'
    assert "<title>Changes · Approve the 0150 change?</title>" in diff
    # The Entry tab holds the entry's own material; the Changes tab holds the diff and its answer.
    assert 'class="md sum"' in page and 'class="md sum"' not in diff
    assert 'class="chg-files"' in diff and 'class="chg-files"' not in page
    assert diff.count("<legend>Your answer</legend>") == 1 and 'class="chg-answer"' in diff
    # The header with its Open button stays on the Entry tab.
    assert 'class="chg"' in page and 'class="chg"' not in diff

    _, one = _get(http, f"/e/{entry['id']}/change?commit={fx.c1}")
    assert _shell(one)["bar"] == a["bar"] and 'aria-current="page">Changes' in _shell(one)["current"][0]

    # The Commits tab is the same page too, with the list beside it as on the Entry tab.
    _, log = _get(http, f"/e/{entry['id']}/commits")
    c = _shell(log)
    assert c["bar"] == a["bar"] and c["title"] == a["title"] and c["pane"]
    assert 'aria-current="page">Commits <span class="etab-n">2</span></a>' in c["current"][0]
    assert c["body"] == ' class="entry split"'
    assert "<title>Commits · Approve the 0150 change?</title>" in log
    assert 'class="crows"' not in page and 'class="chg-commits crows"' in log
    assert 'class="md sum"' not in log and 'class="chg"' not in log and "<legend>Your answer</legend>" not in log
    nav = a["current"][0]
    assert nav.index(">Entry<") < nav.index(">Commits ") < nav.index(">Changes ")


def test_a_commit_diff_steps_to_the_commits_around_it(conn, http, fx):
    """A commit's diff is that commit against the one before it; the row above it says where the commit
    sits and steps to its neighbours, with Previous unavailable on the first and Next on the last."""
    (fx.worktree / "d.txt").write_text("third\n")
    git(fx.worktree, "add", "d.txt")
    git(fx.worktree, "commit", "-q", "-m", "C3: add d.txt")
    c3 = git(fx.worktree, "rev-parse", "HEAD")
    entry = _ask(conn, fx.field(head=c3))
    eid = entry["id"]
    order = [fx.c1, fx.c2, c3]

    def nav(sha):
        _, page = _get(http, f"/e/{eid}/change?commit={sha}")
        row = re.search(r'<nav class="cnav" aria-label="Commits">.*?</nav>', page, re.S).group(0)

        def step(label):
            found = re.search(r'<(a|span) class="btn cnav-step"(?: href="([^"]+)")?( aria-disabled="true")?>(?:<svg.*?</svg>)?'
                              + label, row, re.S)
            return None if found.group(3) else html.unescape(found.group(2))
        shown = re.findall(r'data-new-path="([^"]*)"', page)
        pos = re.search(r'<span class="cnav-pos">([^<]*)</span>', row).group(1)
        all_link = re.search(r'<a class="cnav-all" href="([^"]+)">', row).group(1)
        return pos, step("Previous commit"), step("Next commit"), shown, all_link

    walked = [nav(sha) for sha in order]

    def url(sha):
        return f"/e/{eid}/change?commit={sha}"
    assert [w[:3] for w in walked] == [
        ("Commit 1 of 3", None, url(fx.c2)),
        ("Commit 2 of 3", url(fx.c1), url(c3)),
        ("Commit 3 of 3", url(fx.c2), None),
    ]
    # Each diff holds only what that commit changed since the one before it.
    assert [w[3] for w in walked] == [["a.py"], ["b.md"], ["d.txt"]]
    assert {w[4] for w in walked} == {f"/e/{eid}/change"}
    # All the changes show no step row.
    _, whole = _get(http, f"/e/{eid}/change")
    assert '<nav class="cnav"' not in whole
    assert re.findall(r'data-new-path="([^"]*)"', whole) == ["a.py", "b.md", "d.txt"]


def _answer_action(page: str, lead: str = "") -> str:
    """Where the page's answer form posts, unescaped."""
    return html.unescape(re.search(lead + r'method="post" action="(/e/[^"]+/answer[^"]*)"', page).group(1))


def test_the_tabs_keep_the_list_view(conn, http, fx):
    """Opened from a filtered list, both tabs and every link on Changes keep the filter, so the hidden
    list and Next stay in it, as Back and Next do on the Entry tab."""
    entry = _ask(conn, fx.field())
    eid = entry["id"]
    _, page = _get(http, f"/e/{eid}?kind=ask")
    assert f'<a href="/e/{eid}/change?kind=ask">Changes' in page
    _, diff = _get(http, f"/e/{eid}/change?kind=ask&view=split")
    nav = re.search(r'<nav class="etabs".*?</nav>', diff, re.S).group(0)
    assert f'<a href="/e/{eid}?kind=ask">Entry</a>' in nav and f'href="/e/{eid}/change?kind=ask"' in nav
    assert f'href="/e/{eid}/commits?kind=ask"' in nav
    tools = re.search(r'<div class="chg-tools">.*?</nav></div>', diff, re.S).group(0)
    _, log = _get(http, f"/e/{eid}/commits?kind=ask")
    commits = re.search(r'<ol class="chg-commits crows">.*?</ol>', log, re.S).group(0)
    _, one = _get(http, f"/e/{eid}/change?kind=ask&commit={fx.c1}")
    steps = re.search(r'<nav class="cnav".*?</nav>', one, re.S).group(0)
    links = re.findall(r'href="(/e/[^"]+)"', commits + tools + steps)
    assert len(links) == 2 + 3 + 2  # each commit; Files, Unified and Split; All changes and the next commit
    assert all("kind=ask" in href for href in links)
    assert f'href="/e/{eid}/change?kind=ask&amp;commit={fx.c1}"' in commits
    # The diff's own choices stay out of the tab links: they are cookies.
    assert "view=" not in nav and "commit=" not in nav
    # The answer under the diff posts where the Entry tab's answer posts: the same view, and Next.
    other = _ask(conn, fx.field())
    first = next(e for e in (entry, other) if "next=" in _answer_action(_get(http, f"/e/{e['id']}?kind=ask")[1]))
    on_entry = _answer_action(_get(http, f"/e/{first['id']}?kind=ask")[1])
    on_changes = _answer_action(_get(http, f"/e/{first['id']}/change?kind=ask")[1], 'class="chg-answer" ')
    assert on_changes == on_entry and "kind=ask" in on_changes and "next=" in on_changes
    # A plain list adds nothing.
    _, plain = _get(http, f"/e/{eid}/change")
    nav = re.search(r'<nav class="etabs".*?</nav>', plain, re.S).group(0)
    assert f'<a href="/e/{eid}">Entry</a>' in nav and f'<a href="/e/{eid}/change"' in nav


def test_an_entry_without_a_change_has_no_tabs(conn, http):
    req = validate_request({"title": "Plain question?", "control": APPROVE}, "ask")
    entry = store.create_entry(conn, "ask", req, engine="claude", session_id="s-1")
    _, page = _get(http, f"/e/{entry['id']}")
    assert '<nav class="etabs"' not in page and _shell(page)["body"] == ' class="entry split"'
    for tab in ("change", "commits"):
        status, _ = _get(http, f"/e/{entry['id']}/{tab}")
        assert status == 404, tab


def test_split_view_draws_both_tables_and_is_remembered(conn, http, fx):
    entry = _ask(conn, fx.field())
    page = f"/e/{entry['id']}/change"
    status, cookies, body = _get_cookies(http, page)
    assert status == 200 and cookies == []
    assert 'class="dt sbs' not in body and "df-code both" not in body
    assert re.search(r'<nav class="dview" aria-label="Diff layout"><a href="[^"]*view=unified" aria-current="true">Unified</a>', body)

    status, cookies, body = _get_cookies(http, page + "?view=split")
    assert status == 200
    assert [c.split(";")[0] for c in cookies] == ["ib_diff_view=split"]
    assert re.search(r'<a href="[^"]*view=split" aria-current="true">Split</a>', body)
    a = re.search(r'<details class="df" id="f-1".*?</details>', body, re.S).group(0)
    b = re.search(r'<details class="df" id="f-2".*?</details>', body, re.S).group(0)
    # The unified table stays for a narrow screen; CSS shows one of the two.
    assert '<div class="df-code both"><table class="dt uni">' in a and '<table class="dt sbs">' in a
    assert '<table class="dt uni prose">' in b and '<table class="dt sbs prose">' in b
    sbs = re.search(r'<table class="dt sbs">.*?</table>', a, re.S).group(0)
    line5 = re.search(r'<tr class="ln sp" data-old="5" data-new="5">.*?</tr>', sbs, re.S).group(0)
    assert _halves(line5) == ("del", 5, "add", 5)
    assert 'colspan="6"' in sbs and 'colspan="4"' not in sbs
    # Each table folds on its own: the ids differ.
    folds = re.findall(r'data-fold="(fold-[^"]+)"', a)
    assert len(folds) == len(set(folds)) and {f[5] for f in folds} == {"u", "s"}

    status, cookies, body = _get_cookies(http, page, cookie="ib_diff_view=split")
    assert cookies == [] and '<table class="dt sbs">' in body
    status, cookies, body = _get_cookies(http, page + "?view=sideways", cookie="ib_diff_view=split")
    assert cookies == [] and '<table class="dt sbs">' in body

    # On a commit's page the switch keeps the commit.
    _, _, one = _get_cookies(http, page + f"?commit={fx.c1}")
    assert f'href="{page}?commit={fx.c1}&amp;view=split"' in one


def test_file_tree_nests_changed_files_by_folder():
    F = changes.FileDiff
    diff = changes.Diff([
        F("a.py", "a.py", "modified"),
        F(None, "docs/guide.md", "added"),
        F("src/pkg/c.py", "src/pkg/c.py", "modified"),
        F("src/pkg/d.py", None, "deleted"),
        F("src/top.py", "src/top.py", "modified"),
        F("x/y/z/deep.txt", "x/y/z/deep.txt", "modified"),
    ])
    tree = change_view.file_tree(diff)
    assert tree.startswith('<nav class="ftree" id="ftree" aria-label="Changed files"><p class="ft-h">6 files</p>')
    names = [n.strip() for n in re.findall(r'<span class="ft-name">([^<]*)', tree)]
    # A folder holding one folder and nothing else is one row (x/y/z); src holds a file, so pkg stays its own row.
    assert names == ["a.py", "docs", "guide.md", "src", "pkg", "c.py", "d.py", "top.py", "x/y/z", "deep.txt"]
    links = re.findall(r'<a href="#(f-\d+)" data-f="(f-\d+)" title="([^"]*)">', tree)
    assert links == [
        ("f-1", "f-1", "a.py"), ("f-2", "f-2", "docs/guide.md"), ("f-3", "f-3", "src/pkg/c.py"),
        ("f-4", "f-4", "src/pkg/d.py"), ("f-5", "f-5", "src/top.py"), ("f-6", "f-6", "x/y/z/deep.txt"),
    ]
    assert 'guide.md <span class="df-st">(added)</span>' in tree and 'd.py <span class="df-st">(deleted)</span>' in tree


def test_file_tree_links_each_file_to_its_diff_with_its_counts(conn, http, fx):
    (fx.worktree / "src").mkdir()
    (fx.worktree / "src" / "new.py").write_text("one = 1\ntwo = 2\n")
    git(fx.worktree, "add", ".")
    git(fx.worktree, "commit", "-q", "-m", "C3: add src/new.py")
    head = git(fx.worktree, "rev-parse", "HEAD")
    entry = _ask(conn, fx.field(head=head))
    _, _, body = _get_cookies(http, f"/e/{entry['id']}/change")
    tree = re.search(r'<nav class="ftree".*?</nav>', body, re.S).group(0)
    for target, path in re.findall(r'<a href="#(f-\d+)" data-f="f-\d+" title="([^"]*)">', tree):
        assert re.search(rf'<details class="df" id="{target}" data-old-path="[^"]*" data-new-path="{re.escape(path)}"', body)
    new = re.search(r'title="src/new.py">(.*?)</a>', tree, re.S).group(1)
    assert '<span class="add-n">+2</span> <span class="del-n">\u22120</span>' in new
    assert re.search(r'<li class="ft-dir"><details open><summary>.*?<span class="ft-name">src</span>', tree, re.S)


def test_files_toggle_closes_the_tree_and_is_remembered(conn, http, fx):
    entry = _ask(conn, fx.field())
    page = f"/e/{entry['id']}/change"
    _, cookies, body = _get_cookies(http, page)
    assert '<div class="chg-body"><nav class="ftree"' in body and cookies == []
    assert re.search(r'<a class="ft-toggle" href="[^"]*files=closed" role="button" aria-controls="ftree" aria-expanded="true">', body)

    _, cookies, body = _get_cookies(http, page + "?files=closed")
    assert [c.split(";")[0] for c in cookies] == ["ib_diff_files=closed"]
    assert '<div class="chg-body ft-off">' in body
    assert re.search(r'<a class="ft-toggle" href="[^"]*files=open" role="button" aria-controls="ftree" aria-expanded="false">', body)
    # The flat list stays in the page: it is what a closed tree, or a narrow screen, shows.
    assert '<div class="chg-flist"><h2 class="chg-h">2 files changed</h2>' in body

    _, cookies, body = _get_cookies(http, page, cookie="ib_diff_files=closed")
    assert cookies == [] and '<div class="chg-body ft-off">' in body
    # Both choices on one request set both cookies.
    _, cookies, _ = _get_cookies(http, page + "?view=split&files=open")
    assert sorted(c.split(";")[0] for c in cookies) == ["ib_diff_files=open", "ib_diff_view=split"]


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
    assert 'class="chg"' in page and 'class="etabs"' in page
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
    for path in (f"/e/{entry['id']}", f"/e/{entry['id']}/change", f"/e/{entry['id']}/commits"):
        status, body = _get(http, path)
        text = html.unescape(re.sub(r"<[^>]+>", "", body))
        assert status == 200 and gone in text, path
        assert 'class="etab-n"' not in body, path
        assert "cursor://" not in body
        assert f"{fx.worktree} (removed)" in text
        assert 'class="ln ' not in body and "View changes" not in body


def test_a_branch_with_no_commits_says_so(conn, http, fx):
    entry = _ask(conn, fx.field(head=fx.base_sha))
    _, body = _get(http, f"/e/{entry['id']}/change")
    assert "No changes on this branch." in body
    _, body = _get(http, f"/e/{entry['id']}/commits")
    assert "No commits on this branch." in body and 'aria-current="page">Commits <span class="etab-n">0</span>' in body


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
        assert 'class="chg"' in body and 'class="etabs"' in body and '<div class="frame">' in body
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
        status_c, commits_page = _get(http, f"/e/{entry['id']}/commits")
        assert status_c == 200
        commits = re.search(r'<ol class="chg-commits crows">.*?</ol>', commits_page, re.S).group(0)
        assert fx.c1[:7] in commits and fx.c2[:7] in commits
        assert commits.count('class="add-n"') == 2
        assert merge[:7] not in commits and fx.m2[:7] not in commits
        files = re.search(r'<ul class="chg-files">.*?</ul>', body, re.S).group(0)
        assert "a.py" in files and "b.md" in files and "c.txt" not in files and "d.txt" not in files
        assert NEW_SENTENCE.split()[-1] in html.unescape(body)
        status, one = _get(http, f"/e/{entry['id']}/change?commit={fx.c1}")
        assert status == 200
        assert re.findall(r'data-new-path="([^"]*)"', one) == ["a.py"]


def test_an_earlier_report_of_a_merged_branch_keeps_its_diff(conn, http, fx):
    """The branch got one more commit after the first report (a review's fix), then was merged: the
    merge's second parent is not the commit that report tested. Seen on at-i895 and at-i983."""
    first = _report_without_fork(conn, fx)
    (fx.worktree / "e.txt").write_text("the review's fix\n")
    git(fx.worktree, "add", "e.txt")
    git(fx.worktree, "commit", "-q", "-m", "C3: the review's fix")
    _merge_branch(fx)
    summary = changes.summary(first["change"])
    assert [c.sha for c in summary.commits] == [fx.c2, fx.c1]
    assert sorted(f.path for f in summary.files) == ["a.py", "b.md"]
    assert changes.validate_change(fx.field())["fork"] == fx.base_sha
    _, body = _get(http, f"/e/{first['id']}/change")
    assert "No changes on this branch." not in body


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
    pages = {}
    for tab in ("", "/commits", "/change"):
        status, pages[tab] = _get(http, f"/e/{entry['id']}{tab}")
        assert status == 200, tab
        assert "notice warn chg-gone" not in pages[tab] and "<code>tn/x<" not in pages[tab], tab
    assert "<code>tn/next</code> → <code>main</code>" in pages[""] and "2 commits · 2 files" in pages[""]
    log = pages["/commits"]
    assert "2 commits on <code>tn/next</code> since <code>main</code>" in log
    rows = re.search(r'<ol class="chg-commits crows">.*?</ol>', log, re.S).group(0)
    assert re.findall(r'<a class="crow"[^>]*><code>([0-9a-f]+)</code>', rows) == [s[:7] for s in shas[::-1]]
    assert rows.count('class="add-n"') == len(shas)  # each commit still shows its own size
    body = pages["/change"]
    assert "All changes on <code>tn/next</code> since <code>main</code>" in body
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
