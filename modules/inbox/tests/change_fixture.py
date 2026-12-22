"""A registered git repository with a branch under review, for the change-review tests.

main has a.py (40 lines) and b.md (one paragraph of about 600 characters on one line). The branch
tn/x has C1, which changes a.py lines 5 and 30, and C2, which changes one sentence in the middle of
b.md's paragraph. main then gets M2, a commit the branch does not have. tn/x is checked out in a
worktree beside the repository."""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from agent_inbox import store

GIT_ENV = {
    **os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.com",
}
SENTENCES = [
    "The inbox keeps every question an agent asks and every report it posts.",
    "Each entry stands alone, so a reader who remembers nothing can follow it.",
    "A change under review carries its branch, its target and the tested commit.",
    "The page reads the commits and the diff from the repository itself.",
    "Nothing but those names is posted with the entry, so the payload stays small.",
    "Tiago selects lines in the diff and comments on them before he answers.",
    "The comments go back to the agent that asked, with the answer.",
    "An approval is tied to the commit that was tested, not to the branch name.",
]
OLD_SENTENCE = SENTENCES[3]
NEW_SENTENCE = "The page reads the commits and the diff from the branch's own repository."


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=GIT_ENV,
    ).stdout.strip()


def a_lines(changed: bool) -> str:
    lines = [f"value_{n} = {n}  # line {n}" for n in range(1, 41)]
    if changed:
        lines[4] = "value_5 = 500  # line 5, changed"
        lines[29] = "value_30 = 3000  # line 30, changed"
    return "\n".join(lines) + "\n"


def b_text(changed: bool) -> str:
    sentences = list(SENTENCES)
    if changed:
        sentences[3] = NEW_SENTENCE
    return " ".join(sentences) + "\n"


@dataclass
class Change:
    repo: Path
    worktree: Path
    c1: str
    c2: str
    m2: str
    base_sha: str

    def field(self, **over) -> dict:
        return {
            "repo": str(self.repo), "branch": "tn/x", "base": "main", "head": self.c2,
            "worktree": str(self.worktree),
            "item": {
                "project": "demo", "id": "0150", "title": "Images read as part of the page",
                "url": "https://ana.home/#/issues/demo/0150", "filed": "2026-12-15",
            },
            **over,
        }


def make_change(tmp: Path) -> Change:
    repo = tmp / "demo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "a.py").write_text(a_lines(False))
    (repo / "b.md").write_text(b_text(False))
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "start")
    base_sha = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "tn/x")
    (repo / "a.py").write_text(a_lines(True))
    git(repo, "commit", "-q", "-am", "C1: change a.py lines 5 and 30")
    c1 = git(repo, "rev-parse", "HEAD")
    (repo / "b.md").write_text(b_text(True))
    git(repo, "commit", "-q", "-am", "C2: change one sentence in b.md")
    c2 = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "main")
    (repo / "c.txt").write_text("only on main\n")
    git(repo, "add", "c.txt")
    git(repo, "commit", "-q", "-m", "M2: only on main")
    m2 = git(repo, "rev-parse", "HEAD")
    worktree = tmp / "demo-wt"
    git(repo, "worktree", "add", "-q", str(worktree), "tn/x")
    register(repo)
    return Change(Path(os.path.realpath(repo)), Path(os.path.realpath(worktree)), c1, c2, m2, base_sha)


def register(repo: Path) -> None:
    """Add repo to the test's own project registry (conftest points AGT_PROJECTS_STORE at it)."""
    from agent_projects.store import add_project, load, save
    data = load()
    add_project(data, name="demo", code="dm", roots=[os.path.realpath(repo)])
    save(data)
    store.clear_mapping_caches()
