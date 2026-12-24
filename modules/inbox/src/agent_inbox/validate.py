from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from agent_inbox.constants import (
    CONTROL_TYPES,
    HTML_MAX_BYTES,
    MAX_OPTIONS,
    MIN_OPTIONS,
    PRIORITIES,
    TEXT_SIZES,
)
from agent_inbox.errors import ValidationError

SOURCE_KEYS = {"kind", "project", "id", "title", "url"}
SOURCE_KINDS = {"ana-issue", "github-issue", "github-pr", "file"}
# The shape every request accepted before questions gained canonical sources.
LEGACY_SOURCE_KEYS = {"kind", "ref", "url"}
LEGACY_ISSUE = re.compile(r"(?:(?P<project>[^#/\s]+)[#/\s]+)?(?P<id>[0-9]+)")
TOPIC_ID = re.compile(r"tp-[a-z0-9]+")
# A shared blocker's key, e.g. "ana:main-checkout-dirty". One token, so two askers cannot
# spell the same blocker two ways with different spacing.
BLOCKER_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,119}")


def _options(ctype: str, options: Any) -> list[dict]:
    if not isinstance(options, list) or not (MIN_OPTIONS <= len(options) <= MAX_OPTIONS):
        raise ValidationError(f"{ctype} needs {MIN_OPTIONS}-{MAX_OPTIONS} options")
    seen: set[str] = set()
    clean: list[dict] = []
    for opt in options:
        if not isinstance(opt, dict):
            raise ValidationError("each option needs an id and a label")
        oid = str(opt.get("id") or "").strip()
        label = str(opt.get("label") or "").strip()
        if not oid or not label:
            raise ValidationError("each option needs an id and a label")
        if oid in seen:
            raise ValidationError(f"duplicate option id {oid!r}")
        if oid == "other":
            raise ValidationError("option id 'other' is reserved")
        seen.add(oid)
        item: dict[str, Any] = {"id": oid, "label": label}
        if opt.get("description"):
            item["description"] = str(opt["description"])
        if opt.get("recommended"):
            item["recommended"] = True
        if opt.get("default"):
            item["default"] = True
        clean.append(item)
    return clean


def validate_control(control: Any) -> dict:
    if not isinstance(control, dict):
        raise ValidationError("control must be an object")
    ctype = control.get("type")
    if ctype not in CONTROL_TYPES:
        raise ValidationError(f"control.type must be one of {', '.join(CONTROL_TYPES)}")
    if ctype in ("choice", "multi"):
        options = _options(ctype, control.get("options"))
        if ctype == "choice" and sum(1 for o in options if o.get("default")) > 1:
            raise ValidationError("choice allows at most one default option")
        bridge = control.get("bridge", False)
        if not isinstance(bridge, bool):
            raise ValidationError("control.bridge must be true or false")
        return {"type": ctype, "options": options, **({"bridge": True} if bridge else {})}
    if ctype == "text":
        size = control.get("size", "short")
        if size not in TEXT_SIZES:
            raise ValidationError(f"text size must be one of {', '.join(TEXT_SIZES)}")
        return {"type": "text", "size": size}
    return {"type": "approve"}


def validate_answer(control: dict, value: Any, comment: str | None, *, comments: bool = False) -> Any:
    """comments: the answer carries line comments on a change, which are a revise's reason."""
    ctype = control["type"]
    ids = [o["id"] for o in control.get("options", [])]
    if ctype == "choice":
        blank = value is None or (isinstance(value, str) and not value.strip())
        if (value == "other" or blank) and "other" not in ids:
            if not (comment or "").strip():
                if value == "other":
                    raise ValidationError("other needs a comment")
                raise ValidationError(f"value must be one of {', '.join(ids)}")
            return "other"
        if not isinstance(value, str) or value not in ids:
            raise ValidationError(f"value must be one of {', '.join(ids)}")
        return value
    if ctype == "multi":
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list) or not value or any(v not in ids for v in value):
            raise ValidationError(f"values must be among {', '.join(ids)}")
        return list(dict.fromkeys(value))
    if ctype == "text":
        if not isinstance(value, str) or not value.strip():
            raise ValidationError("text answer is empty")
        return value
    if value not in ("approve", "revise"):
        raise ValidationError("value must be approve or revise")
    if value == "revise" and not (comment or "").strip() and not comments:
        raise ValidationError("revise needs a reason in --comment, or line comments on the change")
    return value


def _expires(raw: Any) -> datetime | None:
    if raw is None:
        return None
    try:
        when = datetime.fromisoformat(str(raw))
    except ValueError as e:
        raise ValidationError(f"expires_at is not an ISO timestamp: {raw!r}") from e
    if when.tzinfo is None:
        raise ValidationError("expires_at needs a timezone offset")
    return when


MAX_LINKS = 6
LINK_LABEL_MAX = 60
LINK_NOTE_MAX = 120
LINK_KEYS = {"label", "url", "note"}
# The picture is what the question asks about, so the page shows it above the answer.
PICTURE_PLACEMENTS = ("asked",)


def _one_line(value: Any, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be text")
    clean = value.strip()
    if "\n" in clean or "\r" in clean:
        raise ValidationError(f"{name} must be one line")
    if len(clean) > limit:
        raise ValidationError(f"{name} is {len(clean)} characters, over the {limit} limit")
    return clean


def validate_links(raw: Any) -> list[dict] | None:
    """The pages the reader opens to answer, drawn as buttons above the answer. Empty is absent."""
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise ValidationError('links must be a list of {"label", "url", "note"} objects')
    if not raw:
        return None
    if len(raw) > MAX_LINKS:
        raise ValidationError(f"links has {len(raw)} items, over the {MAX_LINKS} limit")
    clean: list[dict] = []
    for i, link in enumerate(raw):
        name = f"links[{i}]"
        if not isinstance(link, dict):
            raise ValidationError(f'{name} must be an object with label, url and optional note')
        extra = set(link) - LINK_KEYS
        if extra:
            raise ValidationError(f"{name} takes only label, url and note, not {', '.join(sorted(extra))}")
        item = {"label": _one_line(link.get("label"), f"{name}.label", LINK_LABEL_MAX)}
        raw_url = link.get("url")
        url = raw_url.strip() if isinstance(raw_url, str) else ""
        try:
            parts = urlsplit(url)
            safe = parts.scheme in {"http", "https"} and bool(parts.hostname)
        except ValueError:
            safe = False
        if not safe or any(ch.isspace() for ch in url):
            raise ValidationError(f"{name}.url must be an HTTP(S) URL")
        item["url"] = url
        if link.get("note") is not None and (not isinstance(link["note"], str) or link["note"].strip()):
            item["note"] = _one_line(link["note"], f"{name}.note", LINK_NOTE_MAX)
        clean.append(item)
    return clean


def validate_digest(raw: Any) -> str | None:
    """Markdown the options act on, shown open above the answer. Empty is absent."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationError("digest must be text")
    return raw if raw.strip() else None


def validate_picture(raw: Any) -> str | None:
    if raw is None or raw == "":
        return None
    if raw not in PICTURE_PLACEMENTS:
        raise ValidationError('picture must be "asked" (the question asks about its picture) or left out')
    return raw


UPDATE_FIELDS = ("title", "summary", "context", "detail", "html", "links", "digest", "picture")


def validate_update(raw: Any, *, allow_empty: bool = False) -> dict:
    """Fields to replace on an open question or non-archived post. Omitted fields stay as they are.
    allow_empty: the update carries artifacts, so no text field is needed.
    links, digest and picture may be emptied ([], "" or null), which removes them."""
    if not isinstance(raw, dict):
        raise ValidationError("request must be a JSON object")
    extra = set(raw) - set(UPDATE_FIELDS)
    if extra:
        raise ValidationError(f"update takes only {', '.join(UPDATE_FIELDS)}")
    if not allow_empty and not any(key in raw for key in UPDATE_FIELDS):
        raise ValidationError(f"update needs {', '.join(UPDATE_FIELDS[:-1])}, or {UPDATE_FIELDS[-1]}")
    out: dict[str, Any] = {}
    if "links" in raw:
        out["links"] = validate_links(raw["links"])
    if "digest" in raw:
        out["digest"] = validate_digest(raw["digest"])
    if "picture" in raw:
        out["picture"] = validate_picture(raw["picture"])
    if "title" in raw:
        title = raw["title"]
        if not isinstance(title, str) or not title.strip() or "\n" in title:
            raise ValidationError("title must be one non-empty line")
        out["title"] = title.strip()
    for key in ("summary", "context", "detail", "html"):
        if key not in raw:
            continue
        value = raw[key]
        if not isinstance(value, str) or not value.strip():
            raise ValidationError(f"{key} must be text")
        if key == "html" and len(value.encode()) > HTML_MAX_BYTES:
            raise ValidationError("html exceeds 2 MB")
        out[key] = value
    return out


def normalize_source(source: Any, *, project: str = "", stored: bool = False) -> dict | None:
    """Accept canonical sources and the historical kind/ref/url shape."""
    if source is None:
        return None
    if isinstance(source, str):
        source = {"kind": "ana-issue", "ref": source}
    if isinstance(source, dict) and source.get("url") == "":
        # Some earlier writers sent an empty url for "no link".
        source = {key: value for key, value in source.items() if key != "url"}
    if not isinstance(source, dict) or set(source) - (SOURCE_KEYS | {"ref"}):
        raise ValidationError("source takes kind, project, id, title and optional url")
    if any(not isinstance(value, str) or (not value.strip() and not (stored and key in {"project", "title"}))
           for key, value in source.items()):
        raise ValidationError("source fields must be non-empty text")
    clean = {key: value.strip() for key, value in source.items()}
    if "url" in clean:
        try:
            url = urlsplit(clean["url"])
            safe_url = url.scheme in {"http", "https"} and bool(url.hostname)
        except ValueError:
            safe_url = False
        if not safe_url:
            if not stored:
                raise ValidationError("source.url must be an HTTP(S) URL")
            clean.pop("url")

    ref = clean.pop("ref", None)
    kind = {"issue": "ana-issue", "ana": "ana-issue", "pull-request": "github-pr"}.get(clean.get("kind"), clean.get("kind"))
    if ref and kind in SOURCE_KINDS:
        match = LEGACY_ISSUE.fullmatch(ref) if kind == "ana-issue" else None
        if kind != "ana-issue" or match:
            clean["kind"] = kind
            clean.setdefault("id", match["id"] if match else ref)
            clean["project"] = clean.get("project") or (match["project"] if match else None) or project
            # Older references did not record an issue title.
            clean.setdefault("title", "")
            return clean

    if {"kind", "project", "id", "title"} <= clean.keys() and clean["kind"] in SOURCE_KINDS:
        # A source written without a project belongs to the entry's own project.
        clean["project"] = clean["project"] or project
        return clean

    if stored:
        # Historical writers could store free-form references and link-only sources.
        label = ref or clean.get("id") or clean.get("url")
        if not label:
            return None
        return {
            **clean,
            "kind": "legacy",
            "project": clean.get("project") or project,
            "id": label,
            "title": clean.get("title", ""),
        }

    raise ValidationError("source needs kind (ana-issue, github-issue, github-pr, file), project, id and title")


def _request_source(source: Any, *, project: str) -> Any:
    """Normalize a canonical or mappable source; keep the earlier kind/ref/url shape as written.

    Callers already in use send references this contract cannot map to an issue (a
    handoff, a skills review, a file:// link). They stay accepted and display as a
    reference, so a caller written against the earlier contract does not lose its entry."""
    try:
        return normalize_source(source, project=project)
    except ValidationError:
        if isinstance(source, dict) and set(source) <= LEGACY_SOURCE_KEYS:
            return source
        raise ValidationError("source takes kind, project, id, title and url (or the earlier kind, ref, url)") from None


def _names_something(source: Any, project: str) -> bool:
    try:
        return normalize_source(source, project=project, stored=True) is not None
    except ValidationError:
        return False


def validate_request(raw: Any, kind: str, *, script: str | None = None, project: str = "") -> dict:
    if not isinstance(raw, dict):
        raise ValidationError("request must be a JSON object")
    title = str(raw.get("title") or "").strip()
    if not title:
        raise ValidationError("title is required")
    if "\n" in title:
        raise ValidationError("title must be one line")
    priority = raw.get("priority") or ("normal" if kind == "ask" else "low")
    if priority not in PRIORITIES:
        raise ValidationError(f"priority must be one of {', '.join(PRIORITIES)}")
    context = raw.get("context")
    if context is not None and not isinstance(context, str):
        raise ValidationError("context must be text")
    html = raw.get("html")
    if html is not None:
        if not isinstance(html, str):
            raise ValidationError("html must be a string")
        if len(html.encode()) > HTML_MAX_BYTES:
            raise ValidationError("html exceeds 2 MB")
    source = _request_source(raw.get("source"), project=project)
    topic = raw.get("topic")
    if topic is not None and not (isinstance(topic, str) and TOPIC_ID.fullmatch(topic)):
        raise ValidationError("topic must be a topic id like tp-7k3q")
    out = {
        "title": title,
        "summary": raw.get("summary"),
        "context": context,
        "detail": raw.get("detail"),
        "html": html,
        "priority": priority,
        "source": source,
        "expires_at": _expires(raw.get("expires_at")),
        "topic": topic,
        "links": validate_links(raw.get("links")),
        "digest": validate_digest(raw.get("digest")),
    }
    picture = validate_picture(raw.get("picture"))
    if picture:
        if kind != "ask":
            raise ValidationError('only a question takes "picture": a report shows its picture in place')
        out["picture"] = picture
    if raw.get("change") is not None:
        from agent_inbox.changes import validate_change
        out["change"] = validate_change(raw["change"])
    blocker = raw.get("blocker")
    if blocker is not None:
        if kind != "ask":
            raise ValidationError("only a question takes a blocker")
        if not (isinstance(blocker, str) and BLOCKER_KEY.fullmatch(blocker)):
            raise ValidationError("blocker must be one token like ana:main-checkout-dirty (letters, digits, . _ : / @ -)")
        out["blocker"] = blocker
    if kind == "ask":
        if script and not (topic or _names_something(source, project)):
            raise ValidationError("a script ask needs a source or topic")
        if "control" not in raw:
            raise ValidationError("ask needs a control")
        out["control"] = validate_control(raw["control"])
    else:
        if "control" in raw:
            raise ValidationError("post takes no control")
        post_class = raw.get("class", "report")
        if post_class not in ("report", "activity"):
            raise ValidationError("post class must be report or activity")
        out["class"] = post_class
    return out