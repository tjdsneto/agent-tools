from __future__ import annotations

import re
import secrets

# No 0/1/i/l/o: old ids are read off a phone and typed into Telegram.
ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"
ID_PREFIX = "ib-"
ID_LEN = 4
NO_PROJECT_CODE = "x"
KIND_LETTER = {"ask": "q", "post": "i"}

OLD_ID_RE = re.compile(rf"^{re.escape(ID_PREFIX)}[{ALPHABET}]{{{ID_LEN}}}$")
# Project codes are 2–3 letters, or the reserved `x`. The number starts at 1 with no leading zero.
NEW_ID_RE = re.compile(r"^(?:x|[a-z]{2,3})-[qi][1-9][0-9]*$")


def new_id() -> str:
    """Old random id. Used only while the store still has `ib-` rows waiting to migrate."""
    return ID_PREFIX + "".join(secrets.choice(ALPHABET) for _ in range(ID_LEN))



def format_id(code: str, kind: str, number: int) -> str:
    letter = KIND_LETTER[kind]
    return f"{code}-{letter}{number}"


def is_old_id(value: str) -> bool:
    return bool(OLD_ID_RE.fullmatch(value.casefold()))


def is_new_id(value: str) -> bool:
    return bool(NEW_ID_RE.fullmatch(value.casefold()))


def code_for_project(project: str | None, cwd: str | None = None) -> str:
    """Registry code for the project this entry belongs to, or `x` when it has none."""
    from agent_inbox.store import OTHER_PROJECT, _registry_match, picker_key

    path = project or cwd
    if not path:
        return NO_PROJECT_CODE
    mapped = picker_key(path) or path
    if mapped == OTHER_PROJECT:
        return NO_PROJECT_CODE
    match = _registry_match(mapped) or (None if mapped == path else _registry_match(path))
    if match:
        code = str(match.get("code") or "").strip().casefold()
        if code:
            return code
    return NO_PROJECT_CODE
