"""Topic paths and feed grouping: context lines, intent filtering, and Group by. No I/O."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

GROUPS = ("none", "project", "topic", "intent", "tree")
NO_TOPIC = "No topic"
NO_PROJECT = "No project"


def path_of(row: dict) -> list[dict]:
    path = row.get("topic_path")
    if not isinstance(path, list):
        return []
    return [node for node in path if isinstance(node, dict) and node.get("id")]


def name(node: dict) -> str:
    return node.get("title") or node["id"]


def context(path: list[dict]) -> tuple[str, str] | None:
    """The row's context line (the last two names) and the full path for its title attribute."""
    if not path:
        return None
    names = [name(node) for node in path]
    shown = " › ".join(names[-2:])
    return ("… › " + shown if len(names) > 2 else shown), " › ".join(names)


def intent_of(path: list[dict]) -> dict | None:
    """The asking session's own intent: the last node some session holds as its intent."""
    for node in reversed(path):
        if node.get("kind") == "intent":
            return node
    return path[0] if path else None


def topic_of(path: list[dict]) -> dict | None:
    """The entry's own topic: the last node in its topic path."""
    return path[-1] if path else None


def intents_in(rows: list[dict]) -> list[tuple[str, str]]:
    """(id, title) of every intent in these rows, in feed order."""
    found: dict[str, str] = {}
    for row in rows:
        node = intent_of(path_of(row))
        if node and node["id"] not in found:
            found[node["id"]] = name(node)
    return list(found.items())


def only_intent(rows: list[dict], intent_id: str | None) -> list[dict]:
    if not intent_id:
        return rows
    return [row for row in rows if (intent_of(path_of(row)) or {}).get("id") == intent_id]


@dataclass
class Group:
    key: str | None  # the intent or root topic id; None for the No topic section
    title: str
    lead: dict  # the first row that landed here; the heading names its project
    rows: list[dict] = field(default_factory=list)
    subs: list[Group] = field(default_factory=list)

    def has_question(self) -> bool:
        mine = any(row["kind"] == "ask" and row["state"] == "open" for row in self.rows)
        return mine or any(sub.has_question() for sub in self.subs)


def _ordered(groups: list[Group]) -> list[Group]:
    """Feed order, except that sections holding an open question lead and No topic comes last."""
    return sorted(groups, key=lambda g: (g.key is None, not g.has_question()))


def _project_labels(rows: list[dict]) -> dict[str, str]:
    """Each picker key's name: registry name, Other, or folder name (parent/name on a clash)."""
    from agent_inbox import store

    paths = list(dict.fromkeys(
        store.picker_key(p) or p
        for row in rows if (p := (row.get("asker") or {}).get("project"))
    ))
    names = [store.picker_label(p) for p in paths]
    return {
        p: (f"{Path(p).parent.name}/{label}" if names.count(label) > 1 and p != store.OTHER_PROJECT else label)
        for p, label in zip(paths, names)
    }


def group_rows(rows: list[dict], mode: str) -> list[Group]:
    """project: by project. topic: by topic. intent: by asking intent. tree: nested under root."""
    from agent_inbox import store

    top: dict[str | None, Group] = {}
    if mode == "project":
        labels = _project_labels(rows)
        for row in rows:
            stored = (row.get("asker") or {}).get("project") or None
            project = store.picker_key(stored) if stored else None
            if not project:
                top.setdefault(None, Group(None, NO_PROJECT, row)).rows.append(row)
            else:
                top.setdefault(project, Group(project, labels[project], row)).rows.append(row)
        return _ordered(list(top.values()))
    for row in rows:
        path = path_of(row)
        if not path:
            top.setdefault(None, Group(None, NO_TOPIC, row)).rows.append(row)
            continue
        if mode == "topic":
            topic = topic_of(path)
            top.setdefault(topic["id"], Group(topic["id"], name(topic), row)).rows.append(row)
            continue
        intent = intent_of(path)
        if mode != "tree":
            top.setdefault(intent["id"], Group(intent["id"], name(intent), row)).rows.append(row)
            continue
        root = path[0]
        section = top.setdefault(root["id"], Group(root["id"], name(root), row))
        if intent["id"] == root["id"]:
            section.rows.append(row)
            continue
        sub = next((s for s in section.subs if s.key == intent["id"]), None)
        if sub is None:
            sub = Group(intent["id"], name(intent), row)
            section.subs.append(sub)
        sub.rows.append(row)
    for section in top.values():
        section.subs = _ordered(section.subs)
    return _ordered(list(top.values()))


def blocker_of(row: dict) -> str | None:
    """The blocker an open question waits on; None for anything else, which never clusters."""
    if row.get("kind") == "ask" and row.get("state") == "open":
        return row.get("blocker") or None
    return None


def blocked_item(row: dict) -> str:
    """What a clustered question is blocking: its ana item, else its source's ref, else its own id."""
    asker = row.get("asker") or {}
    source = row.get("source") or {}
    return str(asker.get("item") or source.get("ref") or source.get("id") or row["id"])


def clusters(rows: list[dict]) -> list[tuple[dict, list[dict]]]:
    """Fold open questions with the same blocker key into one entry: (lead, every question in it).

    The lead is the first such row in feed order and the cluster takes its place. A row with no
    blocker, or the only one with its key, comes back as (row, [row])."""
    out: list[tuple[dict, list[dict]]] = []
    at: dict[str, int] = {}
    for row in rows:
        key = blocker_of(row)
        if key is None:
            out.append((row, [row]))
        elif key in at:
            out[at[key]][1].append(row)
        else:
            at[key] = len(out)
            out.append((row, [row]))
    return out
