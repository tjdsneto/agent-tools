"""Picker mapping: registry projects, nested repos, .ana folders, and scratch paths."""
import json
import subprocess
import threading
from http.client import HTTPConnection
from pathlib import Path

from agent_inbox import cli, store, web
from agent_inbox.validate import validate_request
from agent_projects.store import add_project, save
from limits import PATIENCE

CHOICE = {"type": "choice", "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}


def _registry(tmp_path, monkeypatch, *projects):
    path = tmp_path / "registry.json"
    monkeypatch.setenv("AGT_PROJECTS_STORE", str(path))
    data = {"version": 1, "projects": []}
    for item in projects:
        add_project(data, **item)
    save(data)
    return path


def _git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", str(path)], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(path), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-m", "initial"],
        check=True, capture_output=True,
    )
    return path


def _ask(conn, cwd):
    return store.create_entry(
        conn, "ask", validate_request({"title": "Mapped", "control": CHOICE}, "ask"),
        engine="claude", session_id="s-map", cwd=str(cwd),
    )


def test_each_folder_kind_stores_and_maps(conn, tmp_path, monkeypatch):
    umbrella = tmp_path / "am-videos"
    nested = _git_repo(umbrella / "repo")
    (umbrella / ".ana" / "issues").mkdir(parents=True)
    (umbrella / ".ana" / "tmp" / "worker").mkdir(parents=True)
    (umbrella / "tmp" / "bakeoff").mkdir(parents=True)
    shots = umbrella / ".ana" / "runs" / "run" / "documents" / "screenshots"
    shots.mkdir(parents=True)
    git_project = _git_repo(tmp_path / "agent-tools")
    scratch = tmp_path / "scratchpad"
    scratch.mkdir()
    asks = scratch / "asks"
    asks.mkdir()
    other_tmp = tmp_path / "inbox-recipes"
    other_tmp.mkdir()
    diagrams = tmp_path / "diagrams"
    diagrams.mkdir()
    hermes = tmp_path / "hermes-scratch"
    hermes.mkdir()
    projects_dir = tmp_path / "projects"
    (projects_dir / ".ana" / "issues").mkdir(parents=True)
    monkeypatch.setattr(store, "_home_projects_path", lambda: str(projects_dir))
    _registry(
        tmp_path, monkeypatch,
        {"name": "am-videos", "code": "av", "roots": [str(umbrella)]},
        {"name": "agent-tools", "code": "at", "roots": [str(git_project)]},
    )

    cases = {
        git_project: str(git_project.resolve()),
        umbrella: str(umbrella.resolve()),
        nested: str(umbrella.resolve()),
        umbrella / ".ana" / "issues": str(umbrella.resolve()),
        umbrella / ".ana" / "tmp" / "worker": str(umbrella.resolve()),
        umbrella / "tmp" / "bakeoff": str(umbrella.resolve()),
        shots: str(umbrella.resolve()),
        scratch: str(scratch),
        asks: str(asks),
        other_tmp: str(other_tmp),
        diagrams: str(diagrams),
        hermes: str(hermes),
        projects_dir: str(projects_dir),
        projects_dir / ".ana" / "issues": str(projects_dir),
        Path("/"): "/",
    }
    stored = {}
    for cwd, expected in cases.items():
        entry = _ask(conn, cwd)
        stored[str(cwd)] = entry["asker"]["project"]
        assert entry["asker"]["project"] == expected, cwd

    assert store.picker_key(str(nested.resolve())) == str(umbrella.resolve())
    assert store.picker_key(str(scratch)) == store.OTHER_PROJECT
    assert store.picker_key("/") == store.OTHER_PROJECT
    assert store.picker_key("/private/tmp/inbox-recipes-gone") == store.OTHER_PROJECT
    assert store.picker_key(str(projects_dir)) == store.OTHER_PROJECT
    assert store.picker_key(str(projects_dir / ".ana" / "issues")) == store.OTHER_PROJECT
    keys = store.list_picker_projects(conn)
    assert keys[0] in {str(git_project.resolve()), str(umbrella.resolve())}
    assert store.OTHER_PROJECT in keys
    assert str(scratch) not in keys
    assert str(projects_dir) not in keys
    labels = [store.picker_label(key) for key in keys]
    assert len(labels) == len(set(labels))
    assert "projects" not in labels


def test_picker_groups_registered_then_unregistered(conn, tmp_path, monkeypatch):
    registered = tmp_path / "agent-tools"
    registered.mkdir()
    leftover = tmp_path / "side-project"
    leftover.mkdir()
    (leftover / ".ana").mkdir()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    projects_dir = tmp_path / "projects"
    (projects_dir / ".ana").mkdir(parents=True)
    monkeypatch.setattr(store, "_home_projects_path", lambda: str(projects_dir))
    _registry(tmp_path, monkeypatch, {"name": "agent-tools", "code": "at", "roots": [str(registered)]})
    here = _ask(conn, registered)
    side = _ask(conn, leftover)
    other = _ask(conn, scratch)
    home_projects = _ask(conn, projects_dir)

    monkeypatch.setenv("INBOX_ALLOW_INSECURE", "1")
    server = web.make_server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, port = server.server_address
    try:
        client = HTTPConnection(host, port, timeout=PATIENCE)
        client.request("GET", "/")
        page = client.getresponse().read().decode()
        client.close()
        picker = page[page.index('<form class="proj'):page.index("</form>", page.index('<form class="proj'))]
        assert picker.index('<optgroup label="Registered">') < picker.index('<optgroup label="Unregistered">')
        assert ">agent-tools</option>" in picker
        assert ">side-project</option>" in picker
        assert ">Other</option>" in picker
        assert ">scratch</option>" not in picker
        assert ">projects</option>" not in picker
        assert here["id"] in page and side["id"] in page and other["id"] in page
        assert home_projects["id"] in page
        assert ">projects</" not in page

        client = HTTPConnection(host, port, timeout=PATIENCE)
        client.request("GET", "/?project=other")
        resp = client.getresponse()
        assert resp.status == 303
        cookie = resp.getheader("Set-Cookie").split(";")[0]
        resp.read()
        client.close()
        client = HTTPConnection(host, port, timeout=PATIENCE)
        client.request("GET", "/", headers={"Cookie": cookie})
        scoped = client.getresponse().read().decode()
        client.close()
        assert other["id"] in scoped and home_projects["id"] in scoped
        assert here["id"] not in scoped and side["id"] not in scoped
    finally:
        server.shutdown()
        server.server_close()


def test_unregistered_ana_folder_without_git(conn, tmp_path, monkeypatch):
    umbrella = tmp_path / "obra-manager"
    worker = umbrella / ".ana" / "tmp" / "worker"
    worker.mkdir(parents=True)
    lone = tmp_path / "nowhere"
    lone.mkdir()
    _registry(tmp_path, monkeypatch)  # empty registry: 0161 still stores the .ana ancestor
    assert _ask(conn, worker)["asker"]["project"] == str(umbrella)
    assert _ask(conn, lone)["asker"]["project"] == str(lone)


def test_registry_backfill_previews_then_applies(conn, tmp_path, monkeypatch, capsys):
    umbrella = tmp_path / "am-videos"
    nested = umbrella / ".ana" / "tmp" / "worker"
    nested.mkdir(parents=True)
    (umbrella / ".ana").mkdir(exist_ok=True)
    _registry(tmp_path, monkeypatch, {"name": "am-videos", "code": "av", "roots": [str(umbrella)]})
    entry = _ask(conn, nested)
    conn.execute("UPDATE entries SET project = %s WHERE id = %s", (str(nested), entry["id"]))
    assert cli.main(["backfill-registry-projects"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["applied"] is False
    assert preview["changes"] == [{"from": str(nested), "to": str(umbrella.resolve()), "entries": 1}]
    assert store.get_entry(conn, entry["id"])["asker"]["project"] == str(nested)
    assert cli.main(["backfill-registry-projects", "--apply"]) == 0
    assert json.loads(capsys.readouterr().out)["applied"] is True
    assert store.get_entry(conn, entry["id"])["asker"]["project"] == str(umbrella.resolve())
    assert store.get_entry(conn, entry["id"])["asker"]["cwd"] == str(nested)


def test_picker_key_reuses_git_lookup_for_the_same_path(monkeypatch):
    store.clear_mapping_caches()
    calls = {"n": 0}
    orig = store.subprocess.run

    def wrapped(*args, **kwargs):
        cmd = args[0] if args else kwargs.get("args")
        if cmd and cmd[0] == "git":
            calls["n"] += 1
        return orig(*args, **kwargs)

    monkeypatch.setattr(store.subprocess, "run", wrapped)
    first = store.picker_key("/x/agent-tools")
    after_first = calls["n"]
    second = store.picker_key("/x/agent-tools")
    assert first == second == "/x/agent-tools"
    assert after_first >= 1
    assert calls["n"] == after_first
