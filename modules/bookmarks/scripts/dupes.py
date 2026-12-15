#!/usr/bin/env python3
"""Report duplicate bookmark URLs (same URL filed in 2+ places). Never deletes."""
import argparse
import collections
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _bookmarks as b
import _home


def find_dupes(path):
    """{url: [(name, folder), ...]} for every URL appearing more than once."""
    by_url = collections.defaultdict(list)
    for u in b.iter_urls(b.load(path)):
        by_url[u["url"]].append((u.get("name", ""), u["_folder"]))
    return {url: places for url, places in by_url.items() if len(places) > 1}


def render(dupes):
    if not dupes:
        return "No duplicate URLs.\n"
    lines = [f"# Duplicate bookmarks — {len(dupes)} URLs\n",
             "Same URL filed in more than one place. Nothing is deleted; "
             "pick keepers, edit `data/current.json`, then `bookmarks push`.\n"]
    for url, places in sorted(dupes.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"- **{url}** ({len(places)}×)")
        for name, folder in places:
            lines.append(f"  - `{folder}` — {name}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", default=None,
                        help="bookmarks JSON (default: the home's data/current.json)")
    parser.add_argument("--out", help="write a Markdown report here instead of stdout")
    args = parser.parse_args(argv)

    source = args.source or str(_home.data_dir() / "current.json")
    text = render(find_dupes(source))
    if args.out:
        pathlib.Path(args.out).write_text(text, encoding="utf-8")
        print(f"dupes: wrote {args.out}")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
