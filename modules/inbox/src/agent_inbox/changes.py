"""A change under review: a branch's commits and diff, read from its own repository.

An entry's `change` names a repository, a branch, the target it merges into (`base`) and the
tested commit (`head`). Nothing is posted with the entry but those names: the inbox reads the
commits and the diff from the repository, pinned to `head`, when the page is opened.

Only a repository inside a registered project is read (`check_repo`), git is given every
revision after `--end-of-options`, and only what `git log` and `git diff` print for that range is
served. No file of the repository is read any other way."""
from __future__ import annotations

import difflib
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from agent_inbox.errors import ValidationError

CHANGE_KEYS = {"repo", "branch", "base", "head", "worktree", "item", "file"}
ITEM_KEYS = {"project", "id", "title", "url", "filed"}
GIT_TIMEOUT = 15
# A whole-file diff is read first, so every unchanged line can be unfolded in place. Past this
# size the diff is read again with three lines of context, and past it again it is cut off.
DIFF_MAX_BYTES = 3_000_000
FULL_CONTEXT = 100_000
SHORT_CONTEXT = 3
# A run of more than FOLD_MIN unchanged lines is folded, keeping KEEP lines next to each change.
FOLD_MIN = 8
KEEP = 3
# A diff with more changed lines than this starts with every file closed.
BIG_DIFF_LINES = 3000
# Removed and added lines whose words overlap less than this are not word-marked: the marks
# would cover nearly everything and read as noise.
WORD_RATIO = 0.4
_REF = re.compile(r"[^\s\x00-\x1f\x7f~^:?*\[\\]{1,250}")
_TOKEN = re.compile(r"\w+|\s+|[^\w\s]")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")


def _run(repo: str, *args: str) -> subprocess.CompletedProcess:
    """git in repo with no pager, no external diff and no text conversion. A module function so
    tests can see every command that ran."""
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "GIT_PAGER": "cat"}
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", "-C", repo, *args],
        capture_output=True, timeout=GIT_TIMEOUT, env=env,
    )


def _git(repo: str, *args: str) -> str | None:
    try:
        out = _run(repo, *args)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.decode("utf-8", errors="replace")


# --- validation -------------------------------------------------------------------------------


def _ref(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"change.{name} must be text")
    value = value.strip()
    if value.startswith("-"):
        raise ValidationError(f"change.{name} must not start with '-'")
    # No range (`a..b`), reflog (`@{`) or revision syntax (`~ ^ :`): one plain name or hash.
    if not _REF.fullmatch(value) or ".." in value or "@{" in value:
        raise ValidationError(f"change.{name} is not a git ref or commit")
    return value


def _registered(path: str) -> bool:
    from agent_inbox.store import _registry_match
    return _registry_match(path) is not None


def check_repo(repo: Any) -> str:
    """The repository's real path, when it is a git work tree inside a registered project."""
    if not isinstance(repo, str) or not repo.strip():
        raise ValidationError("change.repo must be a folder path")
    if not os.path.isabs(repo.strip()):
        raise ValidationError("change.repo must be an absolute path")
    real = os.path.realpath(repo.strip())
    if not os.path.isdir(real) or not _registered(real):
        raise ValidationError(f"change.repo is not a registered project's folder: {repo.strip()}")
    if (_git(real, "rev-parse", "--is-inside-work-tree") or "").strip() != "true":
        raise ValidationError(f"change.repo is not a git work tree: {repo.strip()}")
    return real


def resolve(repo: str, ref: str) -> str | None:
    """The full commit hash ref names in repo, or None. ref has passed _ref."""
    out = _git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
    sha = (out or "").strip()
    return sha if re.fullmatch(r"[0-9a-f]{40,64}", sha) else None


def _text(value: Any, name: str, *, optional: bool = True) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.strip() or "\n" in value:
        raise ValidationError(f"{name} must be one line of text")
    return value.strip()


def _item(raw: Any) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - ITEM_KEYS:
        raise ValidationError("change.item takes project, id, title, url and filed")
    item = {key: _text(raw.get(key), f"change.item.{key}") for key in ITEM_KEYS if raw.get(key) is not None}
    if "id" not in item or "title" not in item:
        raise ValidationError("change.item needs id and title")
    if "url" in item:
        url = urlsplit(item["url"])
        if url.scheme not in {"http", "https"} or not url.hostname:
            raise ValidationError("change.item.url must be an HTTP(S) URL")
    return item


def _merged_from(repo: str, base: str, head: str) -> str | None:
    """When head is already in base: the first parent of the merge on base's first-parent line that
    brought it in, which is where base stood before the branch came in. None when head is not in
    base, or came in with no merge commit (a fast-forward)."""
    if _git(repo, "merge-base", "--is-ancestor", head, base) is None:
        return None
    # Two lists, because `--ancestry-path` with `--first-parent` misses a merge whose second parent is
    # not head itself: a branch that got more commits after the report, such as a review's fixes.
    line = (_git(repo, "rev-list", "--first-parent", "--merges", "--end-of-options", f"{head}..{base}", "--") or "").split()
    holds_head = set((_git(repo, "rev-list", "--ancestry-path", "--merges", "--end-of-options", f"{head}..{base}", "--") or "").split())
    merges = [sha for sha in line if sha in holds_head]
    if not merges:
        return None
    # rev-list lists newest first: the last one is the first commit on base's line that holds head.
    parent = resolve(repo, f"{merges[-1]}^1")
    if not parent or _git(repo, "merge-base", "--is-ancestor", head, parent) is not None:
        return None
    return parent


def _fork(repo: str, base: str, head: str) -> str | None:
    """The commit the branch left base from, kept with the change so its commits and diff stay
    the same after the branch is merged into base."""
    base_sha = resolve(repo, base)
    if not base_sha:
        return None
    before = _merged_from(repo, base_sha, head)
    out = _git(repo, "merge-base", before or base_sha, head)
    sha = (out or "").strip()
    return sha if re.fullmatch(r"[0-9a-f]{40,64}", sha) else None


def _default_branch(repo: str) -> str | None:
    """The branch origin names as its default, else main or master, when it is in the repository."""
    named = (_git(repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").strip()
    for name in (named.partition("/")[2], "main", "master"):
        if name and _REF.fullmatch(name) and resolve(repo, name):
            return name
    return None


def _target(repo: str, change: dict) -> str:
    """The branch the change is read against: its base, or the default branch once base is gone. A
    base that was another item's branch is deleted when that item ships, and the default branch
    then holds what it held. The base's own name when there is no default branch either."""
    base = change["base"]
    return base if resolve(repo, base) else _default_branch(repo) or base


def _start(repo: str, change: dict, head: str) -> str | None:
    """The commit the change's commits and diff count from, or None when its target is gone too. The
    stored fork when it is still there. Else, for a change stored before forks were kept, the target
    as it is now, or where it stood before the merge when head is already in it."""
    fork = change.get("fork")
    if fork:
        sha = resolve(repo, fork)
        if sha:
            return sha
    target = resolve(repo, _target(repo, change))
    if not target:
        return None
    return _merged_from(repo, target, head) or target


def validate_change(raw: Any) -> dict:
    """The change as stored, or ValidationError naming the field. `head` is stored resolved, so the
    diff stays the tested commit's; `base` keeps the name it was given, so a branch name moves
    with that branch and the three-dot range still shows only this branch's own changes."""
    if not isinstance(raw, dict):
        raise ValidationError("change must be an object")
    extra = set(raw) - CHANGE_KEYS
    if extra:
        raise ValidationError(f"change takes {', '.join(sorted(CHANGE_KEYS))}")
    branch = _ref(raw.get("branch"), "branch")
    base = _ref(raw.get("base"), "base")
    head = _ref(raw.get("head"), "head")
    worktree = _text(raw.get("worktree"), "change.worktree")
    if worktree and not os.path.isabs(worktree):
        raise ValidationError("change.worktree must be an absolute path")
    item = _item(raw.get("item"))
    file = _text(raw.get("file"), "change.file")
    repo = check_repo(raw.get("repo"))
    if not resolve(repo, base):
        raise ValidationError(f"change.base is not a commit in {repo}: {base}")
    head_sha = resolve(repo, head)
    if not head_sha:
        raise ValidationError(f"change.head is not a commit in {repo}: {head}")
    out: dict[str, Any] = {"repo": repo, "branch": branch, "base": base, "head": head_sha}
    fork = _fork(repo, base, head_sha)
    if fork:
        out["fork"] = fork
    if worktree:
        out["worktree"] = worktree
    if item:
        out["item"] = item
    if file:
        out["file"] = file
    return out


# --- reading ----------------------------------------------------------------------------------


@dataclass
class Commit:
    sha: str
    short: str
    subject: str
    when: datetime | None


@dataclass
class FileStat:
    path: str
    old_path: str | None
    added: int | None
    removed: int | None


@dataclass
class Summary:
    """What the header shows. missing: head is no longer in the repository. target: the branch it is
    read against, which is not the change's base once that branch is deleted."""
    repo: str
    target: str = ""
    missing: bool = False
    base_missing: bool = False
    commits: list[Commit] = field(default_factory=list)
    files: list[FileStat] = field(default_factory=list)

    @property
    def added(self) -> int:
        return sum(f.added or 0 for f in self.files)

    @property
    def removed(self) -> int:
        return sum(f.removed or 0 for f in self.files)


def _usable(change: dict) -> str | None:
    """The repository to read, re-checked now: a registration can end, a folder can move."""
    try:
        repo = check_repo(change.get("repo"))
        _ref(change.get("base"), "base")
        _ref(change.get("head"), "head")
    except ValidationError:
        return None
    return repo


def commits(repo: str, base: str, head: str) -> list[Commit]:
    out = _git(repo, "log", "--no-color", "--format=%H%x00%h%x00%cI%x00%s", "--end-of-options", f"{base}..{head}", "--")
    rows = []
    for line in (out or "").splitlines():
        parts = line.split("\x00")
        if len(parts) != 4:
            continue
        try:
            when = datetime.fromisoformat(parts[2])
        except ValueError:
            when = None
        rows.append(Commit(parts[0], parts[1], parts[3], when))
    return rows


@dataclass
class CommitSize:
    files: int
    added: int
    removed: int


def commit_sizes(change: dict) -> dict[str, CommitSize]:
    """Each of the change's commits' own size, by full hash: the files it changes and its added and
    removed lines, measured as its diff is shown (against its first parent). A binary file counts as a
    file with no lines. One git call for the whole branch; empty when the change cannot be read."""
    repo = _usable(change)
    if repo is None:
        return {}
    head = resolve(repo, change["head"])
    base = _start(repo, change, head) if head else None
    if not head or not base:
        return {}
    out = _git(
        repo, "log", "--no-color", "--numstat", "-M", "--diff-merges=first-parent", "--format=%x00%H",
        "--end-of-options", f"{base}..{head}", "--",
    )
    sizes: dict[str, CommitSize] = {}
    size = None
    for line in (out or "").splitlines():
        if line.startswith("\x00"):
            size = sizes.setdefault(line[1:], CommitSize(0, 0, 0))
            continue
        parts = line.split("\t")
        if size is None or len(parts) < 3:
            continue
        size.files += 1
        size.added += int(parts[0]) if parts[0].isdigit() else 0
        size.removed += int(parts[1]) if parts[1].isdigit() else 0
    return sizes


def _numstat(repo: str, *revs: str) -> list[FileStat]:
    out = _git(repo, "diff", "--numstat", "-z", "-M", "--no-ext-diff", "--no-textconv", "--end-of-options", *revs, "--")
    if out is None:
        return []
    fields = out.split("\x00")
    stats, i = [], 0
    while i < len(fields):
        head = fields[i]
        if not head:
            i += 1
            continue
        added, removed, path = (head.split("\t", 2) + ["", ""])[:3]
        old = None
        if not path:
            # A rename: "A\tR\t" then the old and the new path.
            old, path = fields[i + 1], fields[i + 2]
            i += 3
        else:
            i += 1
        stats.append(FileStat(path, old, int(added) if added.isdigit() else None, int(removed) if removed.isdigit() else None))
    return stats


def summary(change: dict) -> Summary:
    repo = _usable(change)
    if repo is None:
        return Summary(change.get("repo") or "", missing=True)
    head = resolve(repo, change["head"])
    if not head:
        return Summary(repo, missing=True)
    base = _start(repo, change, head)
    if not base:
        return Summary(repo, base_missing=True)
    return Summary(
        repo, target=_target(repo, change),
        commits=commits(repo, base, head), files=_numstat(repo, f"{base}...{head}"),
    )


def paths(change: dict, commit: str | None = None) -> set[str]:
    """Every path, old and new, that the branch's diff (or one commit's) shows."""
    repo = _usable(change)
    if repo is None:
        return set()
    head = resolve(repo, change["head"])
    base = _start(repo, change, head) if head else None
    if not head or not base:
        return set()
    stats = _numstat(repo, f"{commit}^", commit) if commit else _numstat(repo, f"{base}...{head}")
    return {p for s in stats for p in (s.path, s.old_path) if p}


def in_range(change: dict, commit: str) -> str | None:
    """The full hash of commit when it is one of the change's own commits, else None."""
    repo = _usable(change)
    if repo is None or not re.fullmatch(r"[0-9a-f]{4,64}", commit or ""):
        return None
    head = resolve(repo, change["head"])
    base = _start(repo, change, head) if head else None
    if not head or not base:
        return None
    sha = resolve(repo, commit)
    return sha if sha and any(c.sha == sha for c in commits(repo, base, head)) else None


# --- the diff ---------------------------------------------------------------------------------


@dataclass
class Line:
    kind: str  # "ctx", "del" or "add"
    old: int | None
    new: int | None
    text: str
    marks: list[tuple[int, int]] = field(default_factory=list)  # changed spans of text, for <del>/<ins>
    noeol: bool = False


@dataclass
class Hunk:
    header: str
    lines: list[Line]


@dataclass
class FileDiff:
    old_path: str | None
    new_path: str | None
    status: str  # "modified", "added", "deleted", "renamed", "copied"
    binary: bool = False
    hunks: list[Hunk] = field(default_factory=list)

    @property
    def path(self) -> str:
        return self.new_path or self.old_path or ""

    @property
    def added(self) -> int:
        return sum(1 for h in self.hunks for ln in h.lines if ln.kind == "add")

    @property
    def removed(self) -> int:
        return sum(1 for h in self.hunks for ln in h.lines if ln.kind == "del")


@dataclass
class Diff:
    files: list[FileDiff]
    cut: bool = False  # the diff was too big and was cut off after the last file shown

    @property
    def changed_lines(self) -> int:
        return sum(f.added + f.removed for f in self.files)


_ESCAPES = {"a": "\a", "b": "\b", "t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}


def _unquote(path: str) -> str:
    """Git quotes a path holding a quote, a backslash or a control character, C style."""
    if not (len(path) >= 2 and path[0] == '"' and path[-1] == '"'):
        return path
    raw, out, i = path[1:-1], bytearray(), 0
    while i < len(raw):
        ch = raw[i]
        if ch == "\\" and i + 1 < len(raw):
            nxt = raw[i + 1]
            if nxt in _ESCAPES:
                out += _ESCAPES[nxt].encode()
                i += 2
                continue
            if re.fullmatch(r"[0-7]{3}", raw[i + 1:i + 4]):
                out.append(int(raw[i + 1:i + 4], 8))
                i += 4
                continue
        out += ch.encode()
        i += 1
    return out.decode("utf-8", errors="replace")


def _side_path(value: str, prefix: str) -> str | None:
    value = _unquote(value.rstrip("\t"))
    if value == "/dev/null":
        return None
    return value[len(prefix):] if value.startswith(prefix) else value


def _git_header_paths(rest: str) -> tuple[str | None, str | None]:
    """'a/x b/x' from a `diff --git` line, when both halves name the same path or are quoted."""
    if rest.startswith('"'):
        end = rest.find('" ', 1)
        if end > 0:
            return _side_path(rest[:end + 1], "a/"), _side_path(rest[end + 2:], "b/")
    half = len(rest) // 2
    a, b = rest[:half], rest[half + 1:]
    if a.startswith("a/") and b.startswith("b/") and a[2:] == b[2:]:
        return a[2:], b[2:]
    parts = rest.split(" b/", 1)
    return (_side_path(parts[0], "a/"), parts[1]) if len(parts) == 2 else (None, None)


def parse(text: str) -> list[FileDiff]:
    """`git diff` output to files, hunks and numbered lines. A hunk's lines are counted from its
    header, so a removed line that starts with "-- " is not taken for a file header."""
    files: list[FileDiff] = []
    cur: FileDiff | None = None
    hunk: Hunk | None = None
    old_no = new_no = left_old = left_new = 0
    for line in text.split("\n"):
        if hunk is not None and (left_old > 0 or left_new > 0):
            sign, body = line[:1], line[1:]
            if sign == "\\":
                if hunk.lines:
                    hunk.lines[-1].noeol = True
                continue
            if sign == " " and left_old > 0 and left_new > 0:
                hunk.lines.append(Line("ctx", old_no, new_no, body))
                old_no, new_no, left_old, left_new = old_no + 1, new_no + 1, left_old - 1, left_new - 1
                continue
            if sign == "-" and left_old > 0:
                hunk.lines.append(Line("del", old_no, None, body))
                old_no, left_old = old_no + 1, left_old - 1
                continue
            if sign == "+" and left_new > 0:
                hunk.lines.append(Line("add", None, new_no, body))
                new_no, left_new = new_no + 1, left_new - 1
                continue
            left_old = left_new = 0  # malformed: read the line as a header
        if line.startswith("\\"):
            # "No newline at end of file" after a hunk's last line.
            if hunk is not None and hunk.lines:
                hunk.lines[-1].noeol = True
            continue
        if line.startswith("diff --git "):
            old, new = _git_header_paths(line[len("diff --git "):])
            cur = FileDiff(old, new, "modified")
            files.append(cur)
            hunk = None
            continue
        if cur is None:
            continue
        m = _HUNK.match(line)
        if m:
            old_no, new_no = int(m[1]), int(m[3])
            left_old = int(m[2]) if m[2] is not None else 1
            left_new = int(m[4]) if m[4] is not None else 1
            hunk = Hunk(line, [])
            cur.hunks.append(hunk)
            continue
        if line.startswith("new file mode"):
            cur.status = "added"
        elif line.startswith("deleted file mode"):
            cur.status = "deleted"
        elif line.startswith("rename from "):
            cur.status, cur.old_path = "renamed", _unquote(line[len("rename from "):])
        elif line.startswith("rename to "):
            cur.new_path = _unquote(line[len("rename to "):])
        elif line.startswith("copy from "):
            cur.status, cur.old_path = "copied", _unquote(line[len("copy from "):])
        elif line.startswith("copy to "):
            cur.new_path = _unquote(line[len("copy to "):])
        elif line.startswith("--- "):
            cur.old_path = _side_path(line[4:], "a/")
        elif line.startswith("+++ "):
            cur.new_path = _side_path(line[4:], "b/")
        elif line.startswith("Binary files ") or line == "GIT binary patch":
            cur.binary = True
    for f in files:
        if f.status == "added":
            f.old_path = None
        elif f.status == "deleted":
            f.new_path = None
        for h in f.hunks:
            _mark_words(h.lines)
    return files


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text)


def _spans(tokens: list[str], ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Token index ranges to character ranges, joining ranges that only whitespace separates."""
    starts = [0]
    for tok in tokens:
        starts.append(starts[-1] + len(tok))
    text = "".join(tokens)
    spans: list[tuple[int, int]] = []
    for a, b in ranges:
        if a == b:
            continue
        lo, hi = starts[a], starts[b]
        gap = text[spans[-1][1]:lo] if spans else None
        if gap is not None and (gap == "" or gap.isspace()):
            spans[-1] = (spans[-1][0], hi)
        else:
            spans.append((lo, hi))
    return spans


def word_marks(old: str, new: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """The changed parts of a removed line and the added line that replaced it."""
    a, b = _tokens(old), _tokens(new)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if sm.ratio() < WORD_RATIO:
        return [], []
    old_r, new_r = [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op in ("replace", "delete"):
            old_r.append((i1, i2))
        if op in ("replace", "insert"):
            new_r.append((j1, j2))
    return _spans(a, old_r), _spans(b, new_r)


def _mark_words(lines: list[Line]) -> None:
    """Pair each run of removed lines with the added lines right after it, one to one."""
    i = 0
    while i < len(lines):
        if lines[i].kind != "del":
            i += 1
            continue
        j = i
        while j < len(lines) and lines[j].kind == "del":
            j += 1
        k = j
        while k < len(lines) and lines[k].kind == "add":
            k += 1
        for d, a in zip(lines[i:j], lines[j:k]):
            d.marks, a.marks = word_marks(d.text, a.text)
        i = k


def diff(change: dict, commit: str | None = None) -> Diff | None:
    """The branch's diff against its target, or one of its commits' own. None when head is gone."""
    repo = _usable(change)
    if repo is None:
        return None
    head = resolve(repo, change["head"])
    base = _start(repo, change, head) if head else None
    if not head or not base:
        return None
    revs = (f"{commit}^", commit) if commit else (f"{base}...{head}",)
    out = ""
    for context in (FULL_CONTEXT, SHORT_CONTEXT):
        out = _git(
            repo, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "-M", f"--unified={context}",
            "--end-of-options", *revs, "--",
        )
        if out is None:
            return None
        if len(out.encode()) <= DIFF_MAX_BYTES:
            return Diff(parse(out))
    # Still too big with three lines of context: keep the files that fit.
    cut = out.encode()[:DIFF_MAX_BYTES].decode("utf-8", errors="ignore")
    cut = cut[:cut.rfind("\ndiff --git ")] if "\ndiff --git " in cut else cut
    return Diff(parse(cut), cut=True)


# --- folding ----------------------------------------------------------------------------------


@dataclass
class Fold:
    lines: list[Line]


def rows(hunk: Hunk) -> list[Line | Fold]:
    """The hunk's lines with each run of more than FOLD_MIN unchanged lines folded, keeping KEEP
    lines of it next to each change it touches."""
    out: list[Line | Fold] = []
    lines, i = hunk.lines, 0
    while i < len(lines):
        if lines[i].kind != "ctx":
            out.append(lines[i])
            i += 1
            continue
        j = i
        while j < len(lines) and lines[j].kind == "ctx":
            j += 1
        run = lines[i:j]
        if len(run) > FOLD_MIN:
            before = KEEP if i > 0 else 0
            after = KEEP if j < len(lines) else 0
            if len(run) - before - after > 0:
                out.extend(run[:before])
                out.append(Fold(run[before:len(run) - after]))
                out.extend(run[len(run) - after:])
                i = j
                continue
        out.extend(run)
        i = j
    return out
