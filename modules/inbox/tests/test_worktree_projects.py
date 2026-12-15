import json
import subprocess

from agent_inbox import cli, store
from agent_inbox.validate import validate_request


def test_worktree_project_and_backfill(conn, tmp_path, capsys):
    repo = tmp_path / "main repo"
    worktree = tmp_path / "linked"
    removed = tmp_path / "removed"
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    subprocess.run(["git", "init", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-m", "initial"],
        check=True,
    )
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "--detach", str(worktree)], check=True)
    nested = worktree / "nested"
    nested.mkdir()

    def ask(cwd):
        req = validate_request({
            "title": "Worktree question", "control": {"type": "text"},
            "source": {"kind": "file", "project": "repo", "id": "notes.md", "title": "Notes"},
        }, "ask")
        return store.create_entry(conn, "ask", req, script="fixture", cwd=str(cwd))

    linked = ask(nested)
    assert linked["asker"]["project"] == str(repo.resolve())
    assert linked["asker"]["cwd"] == str(nested)
    assert ask(repo)["asker"]["project"] == str(repo.resolve())
    other = ask(unrelated)
    assert other["asker"]["project"] == str(unrelated)

    old = ask(removed)
    conn.execute("UPDATE entries SET project = %s WHERE id = %s", (str(worktree.resolve()), linked["id"]))
    args = ["backfill-worktree-projects", "--map", str(removed), str(repo.resolve())]
    assert cli.main(args) == 0
    preview = json.loads(capsys.readouterr().out)
    assert {c["from"] for c in preview["changes"]} == {str(removed), str(worktree.resolve())}
    assert not preview["applied"]
    assert store.get_entry(conn, linked["id"])["asker"]["project"] == str(worktree.resolve())
    assert store.get_entry(conn, old["id"])["asker"]["project"] == str(removed)

    assert cli.main([*args, "--apply"]) == 0
    assert json.loads(capsys.readouterr().out) == {**preview, "applied": True}
    assert store.get_entry(conn, linked["id"])["asker"] == linked["asker"]
    assert store.get_entry(conn, old["id"])["asker"] == {**old["asker"], "project": str(repo.resolve())}
    assert store.get_entry(conn, other["id"])["asker"] == other["asker"]
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out) == {"changes": [], "applied": False}
