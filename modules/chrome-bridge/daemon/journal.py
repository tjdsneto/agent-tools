"""Append-only change journal: one JSON object per line, never rewritten.

The journal is observation, not truth. `bookmarks pull` remains the only thing that
refreshes current.json; this exists so `bookmarks status` can say *what* changed.
Never reconstruct state from these records.
"""
import datetime
import json
import pathlib


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _stamp(dt):
    """Fixed-width UTC stamp, always with microseconds.

    isoformat() omits the fractional part only when microsecond == 0, which makes stamps
    vary in width — and "." sorts below "Z", so a sub-second event would compare as
    EARLIER than a whole-second one in the same second. read_since relies on
    lexicographic order matching chronological order, so the width must never vary.
    Always-present microseconds gives that without discarding sub-second ordering, which
    an append-only log cannot recover once dropped.
    """
    return (
        dt.astimezone(datetime.timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def month_file(journal_dir, now=None):
    return pathlib.Path(journal_dir) / f"{(now or _now()):%Y-%m}.jsonl"


def append(journal_dir, record, errors_path=None, now=None):
    """Append one record. Returns the file written, or None on failure.

    A journal write failure must never take the daemon down and must never vanish, so
    failures land in errors_path instead of raising.

    The daemon's clock always wins: `ts` is applied AFTER the caller's fields, because
    the extension is a remote clock we do not trust to order our own log.
    """
    now = now or _now()
    line = json.dumps({**record, "ts": _stamp(now)}, ensure_ascii=False)
    path = month_file(journal_dir, now)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # One line per open/append. On POSIX an O_APPEND write of a short line is
        # atomic enough that concurrent daemon threads cannot interleave partial lines.
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        return path
    except OSError as err:
        if errors_path:
            try:
                with pathlib.Path(errors_path).open("a", encoding="utf-8") as handle:
                    handle.write(f"{_stamp(now)}\t{err}\t{line}\n")
            except OSError:
                pass
        return None


def read_since(journal_dir, ts):
    """Every record with ts strictly greater than the given ISO stamp, oldest first.

    Reads skip malformed lines and records with no `ts`, which looks like it contradicts
    this module's "never drop an event silently" rule. It does not: that rule governs
    *writing*, where a lost event is unrecoverable. Reading has the opposite duty — a
    single truncated line from a hard kill must not break `bookmarks status` forever, so
    tolerating junk is the correct trade. Nothing writes these files except append(),
    which always stamps, so a ts-less record cannot arise today.
    """
    journal_dir = pathlib.Path(journal_dir)
    if not journal_dir.is_dir():
        return []
    out = []
    for path in sorted(journal_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("ts", "") > ts:
                out.append(record)
    return out
