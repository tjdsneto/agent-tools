#!/usr/bin/env python3
"""Probe each bookmark URL and report likely-dead ones. Never mutates bookmarks.
Flags rather than deletes: auth-walled / bot-blocked / transient -> 'unknown'."""
import sys, pathlib, urllib.request, urllib.error, ssl, concurrent.futures as cf
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _bookmarks as b
import _home

TIMEOUT = 10
MAX_WORKERS = 16
CTX = ssl.create_default_context()

def probe(u):
    url = u["url"]
    if not url.startswith(("http://", "https://")):
        return (u, "skip", "non-http")
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=CTX) as r:
            return (u, "ok", r.status)
    except urllib.error.HTTPError as e:
        if e.code in (403, 405, 429):
            return (u, "unknown", e.code)      # blocked/needs-auth: flag, don't judge dead
        if e.code in (404, 410):
            return (u, "dead", e.code)
        return (u, "unknown", e.code)
    except (urllib.error.URLError, TimeoutError, ssl.SSLError, ConnectionError):
        return (u, "unknown", "unreachable")
    except Exception as e:  # noqa: BLE001 - report anything odd as unknown
        return (u, "unknown", type(e).__name__)

def main():
    src = sys.argv[1] if len(sys.argv) > 1 else str(_home.data_dir() / "current.json")
    dst = sys.argv[2] if len(sys.argv) > 2 else str(_home.data_dir() / "reports/dead-links.md")
    urls = list(b.iter_urls(b.load(src)))
    with cf.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        results = list(ex.map(probe, urls))
    dead = [(u, c) for (u, s, c) in results if s == "dead"]
    unknown = [(u, c) for (u, s, c) in results if s == "unknown"]
    lines = [f"# Dead-link report ({len(urls)} checked)", ""]
    lines.append(f"## Dead ({len(dead)}) — recommend removing/quarantining")
    for u, c in dead:
        lines.append(f"- [{c}] [{u['name']}]({u['url']}) — in `{u.get('_folder','')}`")
    lines += ["", f"## Unknown ({len(unknown)}) — blocked/auth/transient; review manually"]
    for u, c in unknown:
        lines.append(f"- [{c}] [{u['name']}]({u['url']}) — in `{u.get('_folder','')}`")
    pathlib.Path(dst).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(dst).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"check-links: {len(dead)} dead, {len(unknown)} unknown -> {dst}")

if __name__ == "__main__":
    main()
