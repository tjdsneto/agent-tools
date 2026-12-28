"""Files and embeds an entry's page can show: images, video, sound, and hosted players.

A file is read once, when the agent names it on the command line, and its bytes live in
the store from then on, so the page keeps working after the agent's worktree is gone.
The page refers to one by name: `src="artifact:shot.png"` in an attribute, or
`{{artifact:shot.png}}` on its own for the right element (img, video, audio, or player).
"""
from __future__ import annotations

import hashlib
import html as html_lib
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

import psycopg
from markdown_it import MarkdownIt
from psycopg.types.json import Jsonb

from agent_inbox.errors import ValidationError

ARTIFACT_MAX_BYTES = 50 * 1024 * 1024
TEXT_MAX_BYTES = 2 * 1024 * 1024
TEXT_VIEW_MAX_BYTES = 256 * 1024
ENTRY_ARTIFACTS_MAX_BYTES = 100 * 1024 * 1024
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")

# Extension -> (mime, kind). SVG and HTML are left out: documents that can carry script.
TYPES = {
    ".png": ("image/png", "image"),
    ".jpg": ("image/jpeg", "image"),
    ".jpeg": ("image/jpeg", "image"),
    ".gif": ("image/gif", "image"),
    ".webp": ("image/webp", "image"),
    ".mp4": ("video/mp4", "video"),
    ".m4v": ("video/mp4", "video"),
    ".mov": ("video/quicktime", "video"),
    ".webm": ("video/webm", "video"),
    ".mp3": ("audio/mpeg", "audio"),
    ".m4a": ("audio/mp4", "audio"),
    ".wav": ("audio/wav", "audio"),
    ".ogg": ("audio/ogg", "audio"),
    ".oga": ("audio/ogg", "audio"),
    ".opus": ("audio/ogg", "audio"),
    ".txt": ("text/plain; charset=utf-8", "text"),
    ".md": ("text/markdown; charset=utf-8", "text"),
    ".markdown": ("text/markdown; charset=utf-8", "text"),
    ".json": ("application/json; charset=utf-8", "text"),
    ".jsonl": ("application/x-ndjson; charset=utf-8", "text"),
    ".csv": ("text/csv; charset=utf-8", "text"),
    ".tsv": ("text/tab-separated-values; charset=utf-8", "text"),
    ".log": ("text/plain; charset=utf-8", "text"),
    ".diff": ("text/plain; charset=utf-8", "text"),
    ".patch": ("text/plain; charset=utf-8", "text"),
    ".yaml": ("text/plain; charset=utf-8", "text"),
    ".yml": ("text/plain; charset=utf-8", "text"),
    ".toml": ("text/plain; charset=utf-8", "text"),
    ".ini": ("text/plain; charset=utf-8", "text"),
    ".cfg": ("text/plain; charset=utf-8", "text"),
    ".conf": ("text/plain; charset=utf-8", "text"),
    ".py": ("text/plain; charset=utf-8", "text"),
    ".js": ("text/javascript; charset=utf-8", "text"),
    ".mjs": ("text/javascript; charset=utf-8", "text"),
    ".ts": ("text/plain; charset=utf-8", "text"),
    ".sh": ("text/plain; charset=utf-8", "text"),
    ".sql": ("text/plain; charset=utf-8", "text"),
    ".xml": ("text/plain; charset=utf-8", "text"),
    ".css": ("text/plain; charset=utf-8", "text"),
}

TABLE = """
CREATE TABLE IF NOT EXISTS artifacts (
    entry_id   text NOT NULL REFERENCES entries (id) ON DELETE CASCADE,
    name       text NOT NULL,
    kind       text NOT NULL CHECK (kind IN ('image', 'video', 'audio', 'text', 'embed')),
    mime       text,
    size       bigint NOT NULL DEFAULT 0,
    sha256     text,
    data       bytea,
    embed      jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (entry_id, name)
)
"""


def _signature_ok(mime: str, head: bytes) -> bool:
    """The first bytes match the type the extension claims, so a renamed text file is refused."""
    if mime == "image/png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/jpeg":
        return head.startswith(b"\xff\xd8\xff")
    if mime == "image/gif":
        return head[:6] in (b"GIF87a", b"GIF89a")
    if mime == "image/webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if mime in ("video/mp4", "video/quicktime", "audio/mp4"):
        return head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip")
    if mime == "video/webm":
        return head.startswith(b"\x1a\x45\xdf\xa3")
    if mime == "audio/mpeg":
        return head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)
    if mime == "audio/wav":
        return head[:4] == b"RIFF" and head[8:12] == b"WAVE"
    if mime == "audio/ogg":
        return head.startswith(b"OggS")
    return False


def _size(n: int) -> str:
    return f"{n / 1048576:.1f} MB" if n >= 104858 else f"{n} bytes"


def check_name(name: str) -> str:
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValidationError(
            f"artifact name {name!r} must be letters, digits, dot, dash or underscore, up to 100, not starting with a dot"
        )
    return name


def _split_spec(spec: str) -> tuple[str | None, str]:
    """`NAME=VALUE` names the artifact; a bare value is named after its file or left to the caller."""
    head, sep, tail = spec.partition("=")
    if sep and NAME.fullmatch(head) and "/" not in head:
        return head, tail
    return None, spec


def read_file(spec: str) -> dict:
    """An artifact from a file the agent named: `PATH` or `NAME=PATH`. Bytes are read now."""
    name, raw_path = _split_spec(spec)
    path = Path(raw_path).expanduser()
    if not path.is_file():
        raise ValidationError(f"attach: {raw_path} is not a file")
    name = check_name(name or path.name)
    ext = Path(name).suffix.lower() or path.suffix.lower()
    if ext not in TYPES:
        allowed = " ".join(sorted(TYPES))
        raise ValidationError(f"attach: {name} is not an allowed type (allowed: {allowed})")
    mime, kind = TYPES[ext]
    max_bytes = min(ARTIFACT_MAX_BYTES, TEXT_MAX_BYTES) if kind == "text" else ARTIFACT_MAX_BYTES
    size = path.stat().st_size
    if size > max_bytes:
        hint = "keep text files concise" if kind == "text" else "host it elsewhere and attach it as an --embed"
        raise ValidationError(
            f"attach: {name} is {_size(size)}, over the {_size(max_bytes)} limit ({hint})"
        )
    data = path.read_bytes()
    if kind == "text":
        if b"\x00" in data:
            raise ValidationError(f"attach: {name} does not look like UTF-8 text")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError(f"attach: {name} does not look like UTF-8 text") from exc
    elif not _signature_ok(mime, data[:16]):
        raise ValidationError(f"attach: {name} does not look like {mime}")
    return {
        "name": name, "kind": kind, "mime": mime, "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(), "data": data, "embed": None,
    }


YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"}


def _youtube_id(url) -> str | None:
    host = url.hostname or ""
    if host in ("youtu.be", "www.youtu.be"):
        vid = url.path.strip("/").split("/")[0]
    elif host in YOUTUBE_HOSTS:
        parts = [p for p in url.path.split("/") if p]
        if parts[:1] == ["watch"]:
            vid = (parse_qs(url.query).get("v") or [""])[0]
        elif len(parts) >= 2 and parts[0] in ("embed", "shorts", "live", "v"):
            vid = parts[1]
        else:
            return None
    else:
        return None
    return vid if YOUTUBE_ID.fullmatch(vid) else None


def embed_for(url: str) -> dict:
    """A hosted recording as a player. Only known video hosts: anything else would be an
    arbitrary iframe, and the frame already lets the agent write its own HTML for that."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("https", "http"):
        raise ValidationError(f"embed: {url!r} is not an http(s) URL")
    vid = _youtube_id(parsed)
    if vid:
        return {
            "provider": "YouTube",
            "player": f"https://www.youtube-nocookie.com/embed/{vid}",
            "link": f"https://www.youtube.com/watch?v={vid}",
        }
    host = parsed.hostname or ""
    if host in ("vimeo.com", "www.vimeo.com", "player.vimeo.com"):
        nums = [p for p in parsed.path.split("/") if p.isdigit()]
        if nums:
            return {
                "provider": "Vimeo",
                "player": f"https://player.vimeo.com/video/{nums[0]}",
                "link": f"https://vimeo.com/{nums[0]}",
            }
    raise ValidationError(f"embed: {url!r} is not a YouTube or Vimeo video link")


def read_embed(spec: str) -> dict:
    """An embed from `NAME=URL`."""
    name, url = _split_spec(spec)
    if not name:
        raise ValidationError(f"embed: {spec!r} needs a name, as NAME=URL")
    return {
        "name": check_name(name), "kind": "embed", "mime": None, "size": 0,
        "sha256": None, "data": None, "embed": embed_for(url),
    }


def save(conn: psycopg.Connection, entry_id: str, items: list[dict]) -> list[str]:
    """Store artifacts on an entry, replacing any with the same name. Call inside the
    entry's transaction so a refused batch leaves nothing behind."""
    if not items:
        return []
    names = [item["name"] for item in items]
    if len(set(names)) != len(names):
        raise ValidationError("two artifacts have the same name")
    kept = conn.execute(
        "SELECT COALESCE(sum(size), 0) AS total FROM artifacts WHERE entry_id = %s AND NOT (name = ANY(%s))",
        (entry_id, names),
    ).fetchone()["total"]
    total = int(kept) + sum(item["size"] for item in items)
    if total > ENTRY_ARTIFACTS_MAX_BYTES:
        raise ValidationError(
            f"artifacts on {entry_id} would total {_size(total)}, over the "
            f"{_size(ENTRY_ARTIFACTS_MAX_BYTES)} limit per entry"
        )
    for item in items:
        conn.execute(
            """
            INSERT INTO artifacts (entry_id, name, kind, mime, size, sha256, data, embed)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (entry_id, name) DO UPDATE SET
                kind = EXCLUDED.kind, mime = EXCLUDED.mime, size = EXCLUDED.size, sha256 = EXCLUDED.sha256,
                data = EXCLUDED.data, embed = EXCLUDED.embed, created_at = now()
            """,
            (entry_id, item["name"], item["kind"], item["mime"], item["size"], item["sha256"],
             item["data"], Jsonb(item["embed"]) if item["embed"] else None),
        )
    return names


def listing(conn: psycopg.Connection, entry_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT name, kind, mime, size, sha256, embed FROM artifacts WHERE entry_id = %s ORDER BY created_at, name",
        (entry_id,),
    ).fetchall()
    return [{k: v for k, v in row.items() if v is not None} for row in rows]


def meta(conn: psycopg.Connection, entry_id: str, name: str) -> dict | None:
    """The stored file's type and size, without its bytes. None for an unknown name or an embed."""
    if not NAME.fullmatch(name):
        return None
    return conn.execute(
        "SELECT kind, mime, size, sha256 FROM artifacts WHERE entry_id = %s AND name = %s AND data IS NOT NULL",
        (entry_id, name),
    ).fetchone()


def read_range(conn: psycopg.Connection, entry_id: str, name: str, start: int, length: int) -> bytes:
    row = conn.execute(
        "SELECT substring(data FROM %s FOR %s) AS chunk FROM artifacts WHERE entry_id = %s AND name = %s",
        (start + 1, length, entry_id, name),
    ).fetchone()
    return bytes(row["chunk"]) if row else b""


def _decode_prefix(raw: bytes, truncated: bool) -> str:
    if not truncated:
        return raw.decode("utf-8", errors="replace")
    # A byte cap can split a multi-byte UTF-8 character at the end; trim up to 3 trailing bytes first.
    for cut in range(4):
        end = len(raw) - cut
        if end < 0:
            break
        try:
            return raw[:end].decode("utf-8")
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def read_text_preview(
    conn: psycopg.Connection, entry_id: str, name: str, max_bytes: int | None = None,
) -> tuple[str, int, bool] | None:
    """A bounded UTF-8 slice for an attached text artifact, or None when missing/non-text."""
    found = meta(conn, entry_id, name)
    if found is None or found["kind"] != "text":
        return None
    limit = TEXT_VIEW_MAX_BYTES if max_bytes is None else max_bytes
    size = int(found["size"])
    take = min(size, limit)
    raw = read_range(conn, entry_id, name, 0, take) if take else b""
    truncated = size > take
    return _decode_prefix(raw, truncated), size, truncated


def purge(conn: psycopg.Connection) -> int:
    """Artifacts go with the page: 90 days after their entry closed, the same rule as the html."""
    rows = conn.execute(
        """
        DELETE FROM artifacts a USING entries e
        WHERE a.entry_id = e.id
          AND e.state IN ('delivered', 'expired', 'withdrawn', 'superseded', 'undelivered', 'archived')
          AND e.updated_at < now() - interval '90 days'
        RETURNING a.name
        """
    ).fetchall()
    return len(rows)


def url_for(entry_id: str, item: dict) -> str:
    if item["kind"] == "embed":
        return item["embed"]["player"]
    return f"/h/{quote(entry_id)}/a/{quote(item['name'])}?h={(item.get('sha256') or '')[:12]}"


def size_text(n: int) -> str:
    if n >= 1048576:
        return f"{n / 1048576:.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n} bytes"


def _size_label(item: dict) -> str:
    size = int(item.get("size") or 0)
    return f"<span>{html_lib.escape(size_text(size))}</span>" if size else ""


def _element(entry_id: str, item: dict) -> str:
    esc = html_lib.escape
    name = esc(item["name"])
    src = esc(url_for(entry_id, item))
    # A file the inbox draws is a card captioned with its name (frame.py styles it), so a
    # screenshot of a web page never reads as more of the page around it.
    caption = f"<figcaption><b>{name}</b>{_size_label(item)}</figcaption>"
    if item["kind"] == "image":
        # The link opens the file full size; inside the inbox the entry page's viewer takes the click.
        return (
            f'<figure class="inbox-figure"><a href="{src}" data-image="{name}" title="Open {name} full size">'
            f'<img src="{src}" alt="{name}" style="max-width:100%;height:auto"></a>{caption}</figure>'
        )
    if item["kind"] == "video":
        return (
            f'<figure class="inbox-figure"><video src="{src}" controls playsinline preload="metadata" '
            f'style="max-width:100%;height:auto"></video>{caption}</figure>'
        )
    if item["kind"] == "audio":
        return (
            f'<figure class="inbox-figure"><audio src="{src}" controls preload="metadata" style="width:100%"></audio>'
            f"{caption}</figure>"
        )
    if item["kind"] == "text":
        return f'<button type="button" class="inbox-artifact" data-artifact="{name}">{name}</button>'
    embed = item["embed"]
    # The frame is sandboxed, and a nested player inherits that, so some players refuse to
    # play inline; the link under it always works.
    return (
        f'<div class="inbox-embed"><iframe src="{src}" title="{name}" loading="lazy" '
        f'allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
        f'referrerpolicy="strict-origin-when-cross-origin" '
        f'style="display:block;width:100%;aspect-ratio:16/9;border:0"></iframe>'
        f'<a href="{esc(embed["link"])}" rel="noopener">Open {name} on {esc(embed["provider"])}</a></div>'
    )


_PLACEHOLDER = re.compile(r"\{\{\s*artifact:([^}\s]+)\s*\}\}")
_ATTRIBUTE = re.compile(r"""(\b(?:src|href|poster)\s*=\s*)(["'])artifact:([^"']+)\2""", re.IGNORECASE)


TEXT_FIELDS = ("summary", "digest", "context", "detail")
_MENTION = re.compile(r"\bartifact:([A-Za-z0-9][A-Za-z0-9._-]{0,99})")
_MD_PARSER = MarkdownIt("commonmark", {"html": False}).enable("table").enable("strikethrough")


MEDIA = ("image", "video", "audio")


def _in_markdown(text: str) -> tuple[set[str], set[str]]:
    """The names a Markdown field draws with `![caption](artifact:NAME)`, and all it draws, links or names.

    Parsed as the page renders it, so one inside a code span, or inside another link's text, does not count."""
    drawn: set[str] = set()
    named: set[str] = set()
    if "artifact:" not in text:
        return drawn, named
    for token in _MD_PARSER.parse(text):
        depth = 0
        for child in token.children or []:
            if child.type == "text" and not depth:
                named.update(_MENTION.findall(child.content))
                continue
            depth += {"link_open": 1, "link_close": -1}.get(child.type, 0)
            target = str(child.attrGet({"image": "src", "link_open": "href"}.get(child.type, "")) or "")
            if target.startswith("artifact:"):
                (drawn if child.type == "image" else named).add(target[len("artifact:"):])
    return drawn, named | drawn


def in_html(page: str) -> set[str]:
    """The names render() resolves in an html page. One named only in a script is not among them."""
    return {m.group(3) for m in _ATTRIBUTE.finditer(page)} | set(_PLACEHOLDER.findall(page))


def unplaced(entry: dict, items: list[dict], page: str | None = None) -> list[dict]:
    """The files that no text of the entry, no reply and no html page puts anywhere (0191 R-4).

    A link shows nothing, so a picture, clip or sound is placed only where the text draws it or the html
    page has it. A text file is a link wherever it is, so any mention places it. The text can only link a
    hosted player: with no html page the frame shows every one, and with a page any mention places it. The
    entry page shows the rest open above the answer, and the CLI warns the asker about them. page is the
    entry's current html page."""
    drawn = in_html(page or "")
    named = set(drawn)
    for field in TEXT_FIELDS:
        shows, mentions = _in_markdown(entry.get(field) or "")
        drawn |= shows
        named |= mentions
    for event in entry.get("thread") or []:
        if event.get("type") == "reply":
            named.update(_MENTION.findall(event.get("text") or ""))
    placed = {kind: drawn for kind in MEDIA} | ({} if page else {"embed": set()})
    return [item for item in items if item["name"] not in placed.get(item.get("kind"), named)]


def players(entry_id: str, items: list[dict]) -> str:
    """The frame's page for an entry with no html of its own: its hosted players. The entry page draws
    every other kind of file itself."""
    return "\n".join(_element(entry_id, item) for item in items if item["kind"] == "embed")


def render(page: str, entry_id: str, items: list[dict]) -> str:
    """The page with artifact references resolved."""
    by_name = {item["name"]: item for item in items}

    def placeholder(m: re.Match) -> str:
        item = by_name.get(m.group(1))
        if item is None:
            return f"<p>[missing artifact: {html_lib.escape(m.group(1))}]</p>"
        return _element(entry_id, item)

    def attribute(m: re.Match) -> str:
        name = m.group(3)
        item = by_name.get(name)
        url = url_for(entry_id, item) if item else "about:blank"
        extra = ""
        if item and item["kind"] == "text" and m.group(1).lstrip().lower().startswith("href"):
            extra = f' data-artifact="{html_lib.escape(name)}"'
        return f"{m.group(1)}{m.group(2)}{html_lib.escape(url)}{m.group(2)}{extra}"

    return _ATTRIBUTE.sub(attribute, _PLACEHOLDER.sub(placeholder, page))


def to_items(attach: list[str] | None, embed: list[str] | None) -> list[dict]:
    """Read every --attach and --embed up front, before anything is written."""
    items: list[dict[str, Any]] = [read_file(spec) for spec in attach or []]
    items += [read_embed(spec) for spec in embed or []]
    return items
