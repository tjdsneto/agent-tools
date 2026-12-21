"""Shared traversal helpers for the bookmarks scripts (stdlib only)."""
import json, pathlib

ROOTS = ("bookmark_bar", "other", "synced")

def load(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))

def dump(data, path):
    import os, tempfile
    path = pathlib.Path(path)
    text = json.dumps(data, indent=3, ensure_ascii=False)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-bookmarks-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try: os.unlink(tmp)
        except FileNotFoundError: pass
        raise

def iter_urls(data):
    """Yield each url node, annotated with _folder = slash-joined folder path."""
    def walk(node, path):
        for c in node.get("children", []):
            if c.get("type") == "url":
                c = dict(c); c["_folder"] = "/".join(path)
                yield c
            elif c.get("type") == "folder":
                yield from walk(c, path + [c["name"]])
    for root in ROOTS:
        r = data.get("roots", {}).get(root)
        if r:
            yield from walk(r, [r.get("name", root)])
