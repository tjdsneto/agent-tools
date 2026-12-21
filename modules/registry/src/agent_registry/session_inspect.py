"""Read one session's transcript for the board's inspection page.

Answers three questions about a session: which skills it loaded (and how each
arrived), which tool calls it made, and what it cost in tokens and dollars per
turn and per model step. Claude Code and Codex transcripts are read; any other
harness gets an unsupported result naming the harness.

Cost is an estimate at API list prices (`prices.json`). A model the table does
not price keeps its tokens and gets no cost; nothing is guessed.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Iterable

from agent_registry import usage

SUPPORTED = ("claude", "codex")
_PRICES_PATH = Path(__file__).parent / "prices.json"
_CACHE_WRITE_5M = 1.25
_CACHE_WRITE_1H = 2.0
_CACHE_READ_DEFAULT = 0.1
_DETAIL_MAX = 240
_PROMPT_MAX = 400
_TOKEN_KEYS = ("input", "output", "cache_read", "cache_write")

_SECRET_PATTERNS = (
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), False),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), False),
    (re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}"), False),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{16,}"), True),
    (re.compile(r"(?i)((?:password|passwd|token|secret|api[_-]?key)\s*[=:]\s*)['\"]?[^\s'\"$]{8,}"), True),
)
_SKILL_PATH_RE = re.compile(r"([~\w./@+-]*?)([\w.@+-]+)/SKILL\.md")
_HOOK_SKILL_RE = re.compile(r"content of your '([^']+)' skill")
_FRONTMATTER_NAME_RE = re.compile(r"(?m)^---[ \t]*\r?\nname:[ \t]*([^\s]+)")
_HEADING_RE = re.compile(r"(?m)^#[ \t]+([A-Za-z0-9_.:-]+)")
_COMMAND_NAME_RE = re.compile(r"<command-name>\s*([^<]+?)\s*</command-name>")
_COMMAND_ARGS_RE = re.compile(r"<command-args>([\s\S]*?)</command-args>")
_CODEX_SKILL_LINE_RE = re.compile(r"(?m)^- (.+?): (.*?)\s*\(file: ([^)]*SKILL\.md)\)\s*$")
_BASE_DIR_RE = re.compile(r"(?m)^Base directory for this skill:[ \t]*(\S[^\n]*?)[ \t]*$")
_SKILLS_BLOCK_RE = re.compile(r"<skills_instructions>[\s\S]*?</skills_instructions>")
_CODEX_ROOT_RE = re.compile(r"(?m)^- `(r\d+)` = `([^`]+)`")
_ROOT_ALIAS_RE = re.compile(r"^(r\d+)/(.+)$")
_REASON_MAX = 300
_SNIPPET_MAX = 160
_NAMED_IN_MAX = 3
_SKILL_FILE_MAX = 256 * 1024
_EXIT_CODE_RE = re.compile(r"(?i)(?:exit(?:ed)?(?: with)? code[: ]+|[\"']?exit_code[\"']?\s*[:=]\s*)([1-9]\d*)")
_DATE_SUFFIX_RE = re.compile(r"-\d{8}$")


def redact(text: str) -> str:
    for pattern, keep_prefix in _SECRET_PATTERNS:
        text = pattern.sub((lambda m: m.group(1) + "[REDACTED]") if keep_prefix else "[REDACTED]", text)
    return text


def _clip(text: str, limit: int = _DETAIL_MAX) -> str:
    text = " ".join(str(text).split())
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return redact(text)


# --- prices -----------------------------------------------------------------


def load_prices(path: Path | None = None) -> dict[str, Any]:
    try:
        data = json.loads((path or _PRICES_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"models": {}}
    if not isinstance(data, dict) or not isinstance(data.get("models"), dict):
        return {"models": {}}
    return data


def _price_entry(model: str | None, prices: dict[str, Any]) -> dict[str, Any] | None:
    if not model:
        return None
    models = prices.get("models") or {}
    name = model.strip().lower()
    name = re.sub(r"\[[^\]]*\]$", "", name)
    for candidate in (name, _DATE_SUFFIX_RE.sub("", name), name.split("/")[-1]):
        entry = models.get(candidate)
        if isinstance(entry, dict):
            return entry
    return None


def step_cost(model: str | None, tokens: dict[str, int], prices: dict[str, Any], *, speed: str | None = None) -> float | None:
    """USD for one model call, or None when the model or its speed has no price."""
    entry = _price_entry(model, prices)
    if entry is None:
        return None
    rates = entry
    long_ctx = entry.get("long_context")
    prompt = tokens["input"] + tokens["cache_read"] + tokens["cache_write"]
    if isinstance(long_ctx, dict) and prompt > int(long_ctx.get("above_tokens") or 0):
        rates = {**entry, **long_ctx}
    try:
        rate_in = float(rates["input"])
        rate_out = float(rates["output"])
    except (KeyError, TypeError, ValueError):
        return None
    rate_read = float(rates.get("cache_read", rate_in * _CACHE_READ_DEFAULT))
    write_1h = tokens.get("cache_write_1h", 0)
    write_5m = max(tokens["cache_write"] - write_1h, 0)
    cost = (
        tokens["input"] * rate_in
        + tokens["output"] * rate_out
        + tokens["cache_read"] * rate_read
        + write_5m * rate_in * _CACHE_WRITE_5M
        + write_1h * rate_in * _CACHE_WRITE_1H
    ) / 1_000_000
    if speed and speed != "standard":
        multiplier = entry.get(f"{speed}_multiplier")
        if not isinstance(multiplier, (int, float)):
            return None
        cost *= float(multiplier)
    return cost


# --- shared result shape -----------------------------------------------------


def _empty_tokens() -> dict[str, int]:
    return {key: 0 for key in _TOKEN_KEYS}


def _add_tokens(into: dict[str, int], tokens: dict[str, int]) -> None:
    for key in _TOKEN_KEYS:
        into[key] += int(tokens.get(key, 0))


class _Builder:
    def __init__(self, prices: dict[str, Any]) -> None:
        self.prices = prices
        self.turns: list[dict[str, Any]] = [self._turn(0, None, None, "")]
        self.loads: list[dict[str, Any]] = []
        self.injections: list[dict[str, Any]] = []
        self.available: list[str] | None = None
        # What the session's skill list said about each skill; "" when it gave the name only.
        self.descriptions: dict[str, str] = {}
        self.tools_by_id: dict[str, dict[str, Any]] = {}
        self.loads_by_tool: dict[str, list[dict[str, Any]]] = {}
        # Text that entered the context, in order, to find where a skill was named before it loaded.
        self.context: list[dict[str, Any]] = []
        self._seq = 0
        # Codex names skill folders by root alias ("r0/x/SKILL.md"); the alias's real path.
        self.path_roots: dict[str, str] = {}
        self.first_ts: str | None = None
        self.last_ts: str | None = None
        self.cwd: str | None = None

    @staticmethod
    def _turn(number: int, ts: str | None, prompt: str | None, kind: str) -> dict[str, Any]:
        return {"turn": number, "ts": ts, "prompt": prompt, "kind": kind, "steps": []}

    @property
    def turn(self) -> dict[str, Any]:
        return self.turns[-1]

    def seen(self, ts: Any) -> None:
        # Lines are not always written in time order; keep the earliest and latest.
        if isinstance(ts, str) and ts:
            if self.first_ts is None or ts < self.first_ts:
                self.first_ts = ts
            if self.last_ts is None or ts > self.last_ts:
                self.last_ts = ts

    def next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def add_context(self, label: str, text: str, skills: list[str] | None = None) -> int:
        seq = self.next_seq()
        if text:
            self.context.append({"seq": seq, "turn": self.turn["turn"], "label": label, "text": text, "skills": skills or []})
        return seq

    def new_turn(self, ts: str | None, prompt: str, kind: str = "prompt") -> None:
        self.turns.append(self._turn(len(self.turns), ts, _clip(prompt, _PROMPT_MAX), kind))
        self.add_context(f"your prompt, turn {self.turn['turn']}", prompt)

    def new_step(self, ts: str | None, model: str | None) -> dict[str, Any]:
        step = {"ts": ts, "model": model, "tokens": None, "cost_usd": None, "speed": None, "tools": []}
        self.turn["steps"].append(step)
        return step

    def set_usage(self, step: dict[str, Any], tokens: dict[str, int], speed: str | None = None) -> None:
        step["tokens"] = tokens
        step["speed"] = speed
        step["cost_usd"] = step_cost(step.get("model"), tokens, self.prices, speed=speed)

    def add_tool(self, step: dict[str, Any], tool_id: str | None, name: str, detail: str) -> dict[str, Any]:
        call = {"id": tool_id, "name": name, "detail": _clip(detail), "error": False, "result_chars": None}
        step["tools"].append(call)
        if tool_id:
            self.tools_by_id[tool_id] = call
        return call

    def tool_result(self, tool_id: str | None, text: str, error: bool) -> None:
        call = self.tools_by_id.get(tool_id or "")
        if call is None:
            return
        call["result_chars"] = len(text)
        call["error"] = bool(error)
        # A Skill call's result is a one-line ack; its text arrives in skill_text().
        reads = [load for load in self.loads_by_tool.get(tool_id or "", []) if load["how"] == "file_read" and load["chars"] is None]
        if reads and not error:
            self.skill_text(reads, text)

    def skill_text(self, loads: list[dict[str, Any]], text: str) -> None:
        """The text skills put into the context: its size, and where it says it lives.

        One command can read several SKILL.md files; they share its output, and
        each is marked shared.
        """
        base = _BASE_DIR_RE.search(text)
        for load in loads:
            load["chars"] = len(text)
            load["shared"] = len(loads) > 1
            if base and not load.get("_path"):
                load["_path"] = base.group(1)
        names = [load["name"] for load in loads]
        self.add_context("skill " + ", ".join(names), text, skills=names)

    def load(
        self,
        name: str,
        how: str,
        ts: str | None,
        detail: str = "",
        *,
        tool_id: str | None = None,
        reason: str | None = None,
        path: str | None = None,
    ) -> dict[str, Any] | None:
        name = name.strip()
        if not name:
            return None
        entry = {
            "name": name,
            "how": how,
            "turn": self.turn["turn"],
            "ts": ts,
            "detail": _clip(detail, 160),
            "chars": None,
            "reason": _clip(reason, _REASON_MAX) if reason else None,
            "_seq": self.next_seq(),
            "_path": path,
            "_tool": tool_id,
        }
        self.loads.append(entry)
        if tool_id:
            self.loads_by_tool.setdefault(tool_id, []).append(entry)
        return entry

    def loads_for_tool(self, tool_id: str | None) -> list[dict[str, Any]]:
        return self.loads_by_tool.get(tool_id or "", [])

    def inject(self, ts: str | None, hook: str, event: str, text: str) -> None:
        # Skills are matched in result(), once the whole skill listing is known.
        self.injections.append({
            "turn": self.turn["turn"],
            "ts": ts,
            "hook": hook,
            "event": event,
            "chars": len(text),
            "skills": [],
            "preview": _clip(text, 160),
            "_text": text,
            "_seq": self.add_context(f"{hook} hook, turn {self.turn['turn']}", text),
        })

    def add_available(self, names: Iterable[str], descriptions: dict[str, str] | None = None) -> None:
        current = list(self.available or [])
        for name in names:
            if isinstance(name, str) and name and name not in current:
                current.append(name)
        self.available = current
        for name, text in (descriptions or {}).items():
            if text or name not in self.descriptions:
                self.descriptions[name] = text

    def _match_injected_skills(self) -> None:
        for injection in self.injections:
            text = injection.pop("_text", "")
            seq = injection.pop("_seq", 0)
            spans = injected_skill_spans(text, self.available)
            injection["skills"] = [name for name, _ in spans]
            for index, (skill, start) in enumerate(spans):
                # One hook can paste several skills: each runs until the next one starts.
                begin = 0 if index == 0 else start
                end = spans[index + 1][1] if index + 1 < len(spans) else len(text)
                self.loads.append({
                    "name": skill,
                    "how": "hook",
                    "turn": injection["turn"],
                    "ts": injection["ts"],
                    "detail": _clip(injection["hook"], 160),
                    "chars": end - begin,
                    "shared": len(spans) > 1,
                    "reason": None,
                    "_seq": seq,
                    "_path": None,
                    "_inline": _inline_description(text[begin:end]),
                })
        self.loads.sort(key=lambda load: (load["turn"], load["ts"] or ""))

    def _describe(self, load: dict[str, Any]) -> None:
        listed = _lookup_name(load["name"], self.descriptions)
        # What the model saw in its skill list; None when the list did not name it.
        load["description"] = _clip(listed, 1200) if listed else None
        # True when the model saw the name in its skill list but no description.
        load["listed_name_only"] = listed == ""
        path = load.get("_path") or ""
        alias = _ROOT_ALIAS_RE.match(path)
        if alias and alias.group(1) in self.path_roots:
            path = str(Path(self.path_roots[alias.group(1)]) / alias.group(2))
        on_disk = _disk_description(path, self.cwd) or load.get("_inline") or ""
        # The SKILL.md's own description, when the list showed less (none, or cut short).
        same = " ".join((listed or "").split()) == " ".join(on_disk.split())
        load["file_description"] = _clip(on_disk, 1200) if on_disk and not same else None

    def _named_in(self, load: dict[str, Any]) -> list[dict[str, Any]]:
        """Text that named this skill before it loaded: a prompt, a hook, another skill."""
        if load["how"] not in ("model", "file_read"):
            return []
        patterns = _mention_patterns(load["name"])
        found = []
        seen: set[tuple[str, str]] = set()
        for entry in self.context:
            if entry["seq"] >= load["_seq"] or _name_loaded(load["name"], set(entry["skills"])):
                continue
            match = next((m for m in (p.search(entry["text"]) for p in patterns) if m), None)
            if match is None:
                continue
            snippet = _snippet(entry["text"], match)
            if (entry["label"], snippet) in seen:
                continue
            seen.add((entry["label"], snippet))
            found.append({"label": entry["label"], "turn": entry["turn"], "snippet": snippet})
        # The latest mentions are the likeliest cause.
        return found[-_NAMED_IN_MAX:]

    def _finish_loads(self) -> None:
        for load in self.loads:
            chars = load.get("chars")
            load.setdefault("shared", False)
            load["tokens_est"] = round(chars / 4) if isinstance(chars, int) else None
            self._describe(load)
            load["named_in"] = self._named_in(load)
        for load in self.loads:
            for key in ("_seq", "_path", "_inline"):
                load.pop(key, None)

    def skill_tokens_total(self) -> int:
        """Estimated tokens of skill text in the context; a command that read several skills counts once."""
        total = 0
        counted: set[str] = set()
        for load in self.loads:
            tool = load.pop("_tool", None)
            if not isinstance(load.get("tokens_est"), int):
                continue
            if tool and load.get("shared") and load["how"] == "file_read":
                if tool in counted:
                    continue
                counted.add(tool)
            total += load["tokens_est"]
        return total

    def result(self, agent_type: str, session_id: str, files: list[Path]) -> dict[str, Any]:
        self._match_injected_skills()
        self._finish_loads()
        skill_tokens = self.skill_tokens_total()
        turns = [t for t in self.turns if t["turn"] > 0 or t["steps"]]
        totals = _empty_tokens()
        cost = 0.0
        unpriced: list[str] = []
        by_model: dict[str, dict[str, Any]] = {}
        counts: dict[str, int] = {}
        errors = 0
        calls: list[dict[str, Any]] = []
        for turn in turns:
            turn_tokens = _empty_tokens()
            turn_cost = 0.0
            turn_known = True
            tool_calls = 0
            for step in turn["steps"]:
                for call in step["tools"]:
                    counts[call["name"]] = counts.get(call["name"], 0) + 1
                    errors += 1 if call["error"] else 0
                    tool_calls += 1
                    calls.append({**call, "turn": turn["turn"]})
                tokens = step["tokens"]
                if tokens is None:
                    continue
                _add_tokens(turn_tokens, tokens)
                model = step.get("model") or "unknown"
                bucket = by_model.setdefault(model, {"tokens": _empty_tokens(), "cost_usd": 0.0, "steps": 0, "priced": True})
                _add_tokens(bucket["tokens"], tokens)
                bucket["steps"] += 1
                if step["cost_usd"] is None:
                    turn_known = False
                    bucket["priced"] = False
                    if model not in unpriced:
                        unpriced.append(model)
                else:
                    turn_cost += step["cost_usd"]
                    bucket["cost_usd"] += step["cost_usd"]
            turn["tokens"] = turn_tokens
            turn["cost_usd"] = turn_cost if turn_known else (turn_cost or None)
            turn["cost_complete"] = turn_known
            turn["tool_calls"] = tool_calls
            _add_tokens(totals, turn_tokens)
            cost += turn_cost
        for bucket in by_model.values():
            if not bucket["priced"]:
                bucket["cost_usd"] = None
        steps = sum(len(t["steps"]) for t in turns)
        priced_any = any(b["priced"] for b in by_model.values())
        loaded_names = {load["name"] for load in self.loads}
        available = self.available
        not_loaded = None
        if available is not None:
            not_loaded = [name for name in available if not _name_loaded(name, loaded_names)]
        largest = sorted((c for c in calls if c["result_chars"]), key=lambda c: c["result_chars"], reverse=True)[:8]
        return {
            "supported": True,
            "session_id": session_id,
            "agent_type": agent_type,
            "files": [str(path) for path in files],
            "cwd": self.cwd,
            "started_at": self.first_ts,
            "ended_at": self.last_ts,
            "models": list(by_model.keys()),
            "turn_count": sum(1 for t in turns if t["turn"] > 0),
            "step_count": steps,
            "totals": {
                "tokens": totals,
                "cost_usd": cost if priced_any else None,
                "cost_complete": not unpriced,
                "unpriced_models": unpriced,
                "by_model": by_model,
                "prices_as_of": self.prices.get("as_of"),
                "prices_source": self.prices.get("source"),
            },
            "skills": {
                "loaded": self.loads,
                "available": available,
                "available_not_loaded": not_loaded,
                # As the session's skill list gave it: "" means the model saw the name only.
                "descriptions": {name: _clip(text, 1200) for name, text in self.descriptions.items()},
                "listed_name_only": sum(1 for name in (available or []) if self.descriptions.get(name) == ""),
                "listed_with_description": sum(1 for name in (available or []) if self.descriptions.get(name)),
                "tokens_est_total": skill_tokens,
            },
            "injections": self.injections,
            "tools": {"counts": dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))), "errors": errors, "largest_results": largest},
            "turns": turns,
        }


def _name_loaded(name: str, loaded: set[str]) -> bool:
    if name in loaded:
        return True
    short = name.split(":")[-1]
    return any(item.split(":")[-1] == short for item in loaded)


def detect_injected_skills(text: str, available: list[str] | None) -> list[str]:
    """Skill names a hook pasted into the context, best effort.

    A skill counts when the text names it ("content of your 'x' skill"), carries
    its frontmatter, or opens a section with a heading that is an available
    skill's name.
    """
    return [name for name, _ in injected_skill_spans(text, available)]


def injected_skill_spans(text: str, available: list[str] | None) -> list[tuple[str, int]]:
    """(skill, where its text starts) for each skill a hook pasted, in text order."""
    found: dict[str, int] = {}

    def add(name: str, start: int) -> None:
        # "superpowers:x" and its frontmatter "x" are one skill; keep the earliest start.
        if not name:
            return
        for have in found:
            if _name_loaded(name, {have}):
                found[have] = min(found[have], start)
                return
        found[name] = start

    for match in _HOOK_SKILL_RE.finditer(text):
        add(match.group(1), match.start())
    for match in _FRONTMATTER_NAME_RE.finditer(text):
        add(match.group(1), match.start())
    if available:
        by_short: dict[str, str] = {}
        for name in available:
            by_short.setdefault(name.lower(), name)
            by_short.setdefault(name.split(":")[-1].lower(), name)
        for match in _HEADING_RE.finditer(text):
            token = match.group(1).lower().rstrip(":")
            hit = by_short.get(token)
            if hit:
                add(hit, match.start())
    return sorted(found.items(), key=lambda item: item[1])


def parse_skill_listing(text: str) -> dict[str, str]:
    """Description by skill name from a Claude skill listing; "" for a name listed alone."""
    found: dict[str, str] = {}
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("- "):
            label, sep, description = line[2:].partition(": ")
            # "hotline:dial (hotline:hotline-dial)" lists a display alias after the name.
            current = label.split(" (", 1)[0].strip()
            found[current] = description.strip() if sep else ""
        elif current and line.strip():
            found[current] = (found[current] + " " + line.strip()).strip()
    return found


def _lookup_name(name: str, table: dict[str, str]) -> str | None:
    if name in table:
        return table[name]
    short = name.split(":")[-1]
    for key, value in table.items():
        if key.split(":")[-1] == short:
            return value
    return None


def _frontmatter_description(text: str) -> str:
    if not text.startswith("---"):
        return ""
    end = text.find("\n---", 3)
    if end == -1:
        return ""
    lines = text[3:end].splitlines()
    for index, line in enumerate(lines):
        if not line.startswith("description:"):
            continue
        value = line[len("description:"):].strip()
        if value in (">", ">-", ">+", "|", "|-", "|+"):
            parts = []
            for following in lines[index + 1:]:
                if following and not following[0].isspace():
                    break
                parts.append(following.strip())
            return " ".join(part for part in parts if part)
        return value.strip("'\"")
    return ""


def _inline_description(text: str) -> str:
    """The description in SKILL.md frontmatter that a hook pasted along with the skill."""
    start = re.search(r"(?m)^---[ \t]*\r?\nname:", text)
    return _frontmatter_description(text[start.start():]) if start else ""


def _disk_description(path_text: str, cwd: str | None) -> str:
    """The description in a skill's SKILL.md on disk, for a skill the listing did not describe."""
    raw = path_text.strip()
    if not raw:
        return ""
    path = Path(os.path.expanduser(raw))
    if not path.is_absolute():
        if not cwd:
            return ""
        path = Path(cwd) / path
    if path.name != "SKILL.md":
        path = path / "SKILL.md"
    try:
        if not path.is_file() or path.stat().st_size > _SKILL_FILE_MAX:
            return ""
        return _frontmatter_description(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""


def _mention_patterns(name: str) -> list[re.Pattern[str]]:
    """How a skill's name shows up in text that points at it.

    A name with a colon or a hyphen is distinctive and matches anywhere. A plain
    word ("dataviz", "karen") matches only where it reads as a skill: in quotes or
    backticks, as a slash command, or next to the word "skill".
    """
    candidates = [name]
    short = name.split(":")[-1]
    if short != name:
        candidates.append(short)
    patterns = []
    for candidate in candidates:
        escaped = re.escape(candidate)
        if ":" in candidate or "-" in candidate:
            patterns.append(re.compile(r"(?<![\w-])" + escaped + r"(?![\w-])", re.I))
        else:
            patterns.append(re.compile(
                rf"`/?{escaped}`|['\"]/?{escaped}['\"]|(?<![\w/])/{escaped}\b|\b{escaped} skill\b|\bskill[: ]+{escaped}\b",
                re.I,
            ))
    return patterns


def _snippet(text: str, match: re.Match[str]) -> str:
    start = max(match.start() - 70, 0)
    end = min(match.end() + 70, len(text))
    body = text[start:end]
    clipped = _clip(body, _SNIPPET_MAX)
    tail = "…" if end < len(text) and not clipped.endswith("…") else ""
    return ("…" if start else "") + clipped + tail


def _skill_from_path(text: str, files: dict[str, str] | None = None) -> list[tuple[str, str]]:
    """(skill name, SKILL.md path) for each skill file the text reads.

    A heredoc body is a script's own text, not a file it reads, so it is left out.
    """
    found: list[tuple[str, str]] = []
    text = text.split("<<", 1)[0]
    for match in _SKILL_PATH_RE.finditer(text):
        path = match.group(0)
        name = None
        for file_path, skill in (files or {}).items():
            # Codex lists skill files under root aliases such as r2/<skill>/SKILL.md.
            head, _, rest = file_path.partition("/")
            tail = rest if re.fullmatch(r"r\d+", head) else file_path
            if path == file_path or path.endswith("/" + tail):
                name = skill
                break
        name = name or match.group(2)
        if name not in (have for have, _ in found):
            found.append((name, path))
    return found


# --- JSONL --------------------------------------------------------------------


def _iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    try:
        handle = path.open("rb")
    except OSError:
        return
    with handle:
        for raw in handle:
            try:
                obj = json.loads(raw)
            except ValueError:
                continue
            if isinstance(obj, dict):
                yield obj


def _int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return int(value)


def _block_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(parts)
    return ""


# --- Claude Code --------------------------------------------------------------


def claude_tokens(raw: dict[str, Any]) -> dict[str, int]:
    tokens = {
        "input": _int(raw.get("input_tokens")),
        "output": _int(raw.get("output_tokens")),
        "cache_read": _int(raw.get("cache_read_input_tokens")),
        "cache_write": _int(raw.get("cache_creation_input_tokens")),
    }
    detail = raw.get("cache_creation")
    if isinstance(detail, dict):
        tokens["cache_write_1h"] = _int(detail.get("ephemeral_1h_input_tokens"))
    return tokens


def _claude_prompt(event: dict[str, Any]) -> tuple[str, str] | None:
    """(prompt text, kind) when a user event is something Tiago typed."""
    if event.get("isMeta"):
        return None
    content = (event.get("message") or {}).get("content")
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        texts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
        text = next((t for t in texts if t and not t.lstrip().startswith("<")), None)
        if text is None:
            text = next((t for t in texts if "<command-name>" in t), None)
    else:
        text = content if isinstance(content, str) else None
    if not text:
        return None
    command = _COMMAND_NAME_RE.search(text)
    if command:
        args = _COMMAND_ARGS_RE.search(text)
        return (command.group(1) + (" " + args.group(1).strip() if args and args.group(1).strip() else ""), "slash")
    if text.lstrip().startswith(("<", "[Request interrupted")):
        return None
    return (text, "prompt")


def _claude_tool_detail(name: str, data: Any) -> str:
    if not isinstance(data, dict):
        return str(data or "")
    for key in ("command", "file_path", "path", "pattern", "skill", "url", "query", "description", "prompt"):
        value = data.get(key)
        if isinstance(value, str) and value:
            return value
    try:
        return json.dumps(data, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(data)


def inspect_claude(session_id: str, files: list[Path], prices: dict[str, Any]) -> dict[str, Any]:
    b = _Builder(prices)
    seen_prompts: set[str] = set()
    steps_by_id: dict[str, dict[str, Any]] = {}
    tool_ids: set[str] = set()
    # The model's last words in each message, kept as the reason for a skill call that follows.
    said: dict[str, str] = {}
    for path in files:
        for event in _iter_jsonl(path):
            kind = event.get("type")
            ts = event.get("timestamp")
            b.seen(ts)
            if not b.cwd and isinstance(event.get("cwd"), str):
                b.cwd = event["cwd"]
            if kind == "attachment":
                _claude_attachment(b, event.get("attachment") or {}, ts)
            elif kind == "user":
                _claude_user(b, event, ts, seen_prompts)
            elif kind == "assistant":
                message = event.get("message") or {}
                model = message.get("model")
                if model == "<synthetic>":
                    continue
                mid = message.get("id") or event.get("uuid") or ""
                step = steps_by_id.get(mid)
                if step is None:
                    step = b.new_step(ts, model)
                    steps_by_id[mid] = step
                raw = message.get("usage")
                if isinstance(raw, dict):
                    # Each content block of one message repeats the same usage; keep one.
                    b.set_usage(step, claude_tokens(raw), raw.get("speed"))
                for block in message.get("content") or []:
                    if not isinstance(block, dict):
                        continue
                    words = block.get("text") if block.get("type") == "text" else block.get("thinking") if block.get("type") == "thinking" else None
                    if isinstance(words, str) and words.strip():
                        said[mid] = words
                    if block.get("type") != "tool_use":
                        continue
                    tid = str(block.get("id") or "")
                    if tid and tid in tool_ids:
                        continue
                    tool_ids.add(tid)
                    name = block.get("name") or "?"
                    data = block.get("input") or {}
                    b.add_tool(step, tid, name, _claude_tool_detail(name, data))
                    _claude_skill_from_tool(b, name, data, ts, tid, said.get(mid))
    return b.result("claude", session_id, files)


def _claude_attachment(b: _Builder, att: dict[str, Any], ts: str | None) -> None:
    kind = att.get("type")
    if kind == "skill_listing":
        names = att.get("names")
        content = att.get("content")
        described = parse_skill_listing(content) if isinstance(content, str) else {}
        if isinstance(names, list):
            b.add_available(names, {name: described[name] for name in names if isinstance(name, str) and name in described})
    elif kind == "hook_additional_context":
        text = _block_text(att.get("content"))
        if text:
            b.inject(ts, att.get("hookName") or "hook", att.get("hookEvent") or "", text)
    elif kind == "queued_command" and att.get("humanTurn") is not False:
        prompt = att.get("prompt")
        # A background task's notification arrives queued too; it is not something Tiago typed.
        if isinstance(prompt, str) and prompt.strip() and not prompt.lstrip().startswith("<"):
            b.new_turn(att.get("timestamp") or ts, prompt, "queued")
    elif kind == "hook_success":
        text = att.get("content")
        if isinstance(text, str) and text.strip():
            b.inject(ts, att.get("hookName") or "hook", att.get("hookEvent") or "", text)


def _claude_user(b: _Builder, event: dict[str, Any], ts: str | None, seen_prompts: set[str]) -> None:
    invoked = event.get("invokedSkill")
    content = (event.get("message") or {}).get("content")
    if isinstance(invoked, dict) and invoked.get("name"):
        text = _block_text(content)
        source = event.get("sourceToolUseID")
        if source:
            # The Skill tool's expanded text; the load was recorded at the call.
            loads = b.loads_for_tool(str(source))
            if loads:
                b.skill_text(loads, text)
        else:
            load = b.load(invoked["name"], "slash", ts, invoked.get("path") or "")
            if load is not None:
                b.skill_text([load], text)
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                b.tool_result(block.get("tool_use_id"), _block_text(block.get("content")), bool(block.get("is_error")))
    prompt = _claude_prompt(event)
    if prompt is None:
        return
    prompt_id = event.get("promptId") or event.get("uuid") or ""
    if prompt_id and prompt_id in seen_prompts:
        return
    if prompt_id:
        seen_prompts.add(prompt_id)
    b.new_turn(ts, prompt[0], prompt[1])


def _claude_skill_from_tool(
    b: _Builder, name: str, data: Any, ts: str | None, tool_id: str = "", reason: str | None = None
) -> None:
    if not isinstance(data, dict):
        return
    if name == "Skill" and isinstance(data.get("skill"), str):
        b.load(data["skill"], "model", ts, data.get("args") or "", tool_id=tool_id, reason=reason)
        return
    target = ""
    if name == "Read":
        target = str(data.get("file_path") or "")
    elif name == "Bash":
        target = str(data.get("command") or "")
    if "SKILL.md" in target:
        for skill, path in _skill_from_path(target):
            b.load(skill, "file_read", ts, target, tool_id=tool_id, reason=reason, path=path)


# --- Codex --------------------------------------------------------------------


def codex_tokens(raw: dict[str, Any]) -> dict[str, int]:
    # Codex counts cached input inside input_tokens; split it out.
    cached = _int(raw.get("cached_input_tokens"))
    return {
        "input": max(_int(raw.get("input_tokens")) - cached, 0),
        "output": _int(raw.get("output_tokens")),
        "cache_read": cached,
        "cache_write": _int(raw.get("cache_write_input_tokens")),
    }


def _codex_arguments(payload: dict[str, Any]) -> tuple[str, str]:
    raw = payload.get("arguments")
    if raw is None:
        raw = payload.get("input")
    text = raw if isinstance(raw, str) else json.dumps(raw or {}, ensure_ascii=False)
    detail = text
    try:
        data = json.loads(text) if isinstance(raw, str) else raw
    except ValueError:
        data = None
    if isinstance(data, dict):
        for key in ("cmd", "command", "path", "file_path", "query", "message"):
            value = data.get(key)
            if isinstance(value, list):
                value = " ".join(str(v) for v in value)
            if isinstance(value, str) and value:
                detail = value
                break
    return text, detail


def inspect_codex(session_id: str, files: list[Path], prices: dict[str, Any]) -> dict[str, Any]:
    b = _Builder(prices)
    model: str | None = None
    skill_files: dict[str, str] = {}
    pending: list[tuple[str | None, str, str]] = []
    has_records = False
    counts: list[tuple[int, str | None, dict[str, int]]] = []
    # The model's last words before a tool call, kept as the reason for a skill read.
    said: str | None = None
    for path in files:
        for event in _iter_jsonl(path):
            kind = event.get("type")
            payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
            ptype = payload.get("type")
            ts = event.get("timestamp")
            b.seen(ts)
            if kind == "session_meta" and not b.cwd and isinstance(payload.get("cwd"), str):
                b.cwd = payload["cwd"]
            elif kind == "turn_context" and isinstance(payload.get("model"), str):
                model = payload["model"]
            elif kind == "token_usage_record" and isinstance(payload.get("usage"), dict):
                _codex_step(b, ts, model, pending, codex_tokens(payload["usage"]))
                has_records = True
            elif ptype == "token_count":
                info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
                last = info.get("last_token_usage")
                if isinstance(last, dict):
                    counts.append((len(b.turns) - 1, ts, codex_tokens(last)))
            elif ptype == "user_message" and isinstance(payload.get("message"), str):
                _flush_codex_tools(b, ts, model, pending)
                _codex_turn(b, ts, payload["message"])
            elif ptype == "message" and payload.get("role") == "user":
                prompt = _codex_user_prompt(payload.get("content"))
                if prompt:
                    _flush_codex_tools(b, ts, model, pending)
                    _codex_turn(b, ts, prompt)
                else:
                    text = _block_text(payload.get("content"))
                    b.add_context("AGENTS.md" if text.lstrip().startswith("# AGENTS.md") else "context sent as a user message", text)
            elif ptype == "message" and payload.get("role") == "assistant":
                said = _block_text(payload.get("content")) or said
            elif ptype == "reasoning":
                said = _block_text(payload.get("summary")) or said
            elif ptype == "message" and payload.get("role") == "developer":
                text = _block_text(payload.get("content"))
                if "<skills_instructions>" in text:
                    b.path_roots.update(_CODEX_ROOT_RE.findall(text))
                    found = _CODEX_SKILL_LINE_RE.findall(text)
                    b.add_available((name.strip() for name, _, _ in found), {name.strip(): desc.strip() for name, desc, _ in found})
                    for name, _, file_path in found:
                        skill_files.setdefault(file_path.strip(), name.strip())
                b.add_context("developer instructions", _SKILLS_BLOCK_RE.sub("", text).strip())
            elif ptype in ("function_call", "custom_tool_call"):
                text, detail = _codex_arguments(payload)
                name = payload.get("name") or "?"
                call_id = payload.get("call_id") or payload.get("id")
                pending.append((call_id, name, detail))
                if "SKILL.md" in text:
                    for skill, skill_path in _skill_from_path(text, skill_files):
                        b.load(skill, "file_read", ts, detail, tool_id=call_id, reason=said, path=skill_path)
                said = None
            elif ptype in ("function_call_output", "custom_tool_call_output"):
                _flush_codex_tools(b, ts, model, pending)
                output = payload.get("output")
                text = output if isinstance(output, str) else (_block_text(output) or json.dumps(output or "", ensure_ascii=False))
                b.tool_result(payload.get("call_id"), text, bool(_EXIT_CODE_RE.search(text[:4000])))
    _flush_codex_tools(b, None, model, pending)
    if not has_records and counts:
        # Older rollouts carry only per-response token_count events.
        for turn_index, ts, tokens in counts:
            turn = b.turns[turn_index]
            step = {"ts": ts, "model": model, "tokens": None, "cost_usd": None, "speed": None, "tools": []}
            turn["steps"].append(step)
            b.set_usage(step, tokens)
    return b.result("codex", session_id, files)


_CODEX_INJECTED_PREFIXES = ("<", "# AGENTS.md", "# Files mentioned by the user")
_CODEX_REQUEST_RE = re.compile(r"(?m)^## My request(?: for Codex)?:[ \t]*\n([\s\S]*)")


def _codex_user_prompt(content: Any) -> str | None:
    """The typed part of a Codex user message; None for injected context."""
    if not isinstance(content, list):
        return None
    for block in content:
        text = block.get("text") if isinstance(block, dict) else None
        if not isinstance(text, str) or not text.strip():
            continue
        # A prompt with attached files carries the typed request under "## My request".
        request = _CODEX_REQUEST_RE.search(text)
        if request and request.group(1).strip():
            return request.group(1).strip()
        if not text.lstrip().startswith(_CODEX_INJECTED_PREFIXES):
            return text
    return None


def _codex_turn(b: _Builder, ts: str | None, prompt: str) -> None:
    # Some rollouts record one prompt twice: as a user message and as a user_message event.
    last = b.turn
    if last["turn"] > 0 and not last["steps"] and last["prompt"] == _clip(prompt, _PROMPT_MAX):
        return
    b.new_turn(ts, prompt)


def _codex_step(b: _Builder, ts: str | None, model: str | None, pending: list, tokens: dict[str, int]) -> None:
    step = _flush_codex_tools(b, ts, model, pending)
    if step is None or step["tokens"] is not None:
        step = b.new_step(ts, model)
    b.set_usage(step, tokens)


def _flush_codex_tools(b: _Builder, ts: str | None, model: str | None, pending: list) -> dict[str, Any] | None:
    """Put queued tool calls on a step: the open one, else a new step."""
    last = b.turn["steps"][-1] if b.turn["steps"] else None
    if not pending:
        return last if last is not None and last["tokens"] is None else None
    if last is None or last["tokens"] is not None:
        last = b.new_step(ts, model)
    for call_id, name, detail in pending:
        b.add_tool(last, call_id, name, detail)
    pending.clear()
    return last


# --- entry point ----------------------------------------------------------------


def transcript_files(agent_type: str, session_id: str, *, claude_root: Path | None = None, codex_root: Path | None = None) -> list[Path]:
    if agent_type == "claude":
        root = claude_root or Path.home() / ".claude" / "projects"
        return sorted(usage._claude_files(Path(root), session_id), key=lambda p: p.stat().st_mtime if p.exists() else 0)
    if agent_type == "codex":
        root = codex_root or Path.home() / ".codex" / "sessions"
        return usage._codex_files(Path(root), session_id)
    return []


def inspect_session(
    session_id: str,
    agent_type: str | None = None,
    *,
    claude_root: Path | None = None,
    codex_root: Path | None = None,
    prices: dict[str, Any] | None = None,
) -> dict[str, Any]:
    prices = prices if prices is not None else load_prices()
    kinds = [agent_type] if agent_type else list(SUPPORTED)
    if agent_type and agent_type not in SUPPORTED:
        return {
            "supported": False,
            "session_id": session_id,
            "agent_type": agent_type,
            "reason": (
                f"Inspection does not read {agent_type} transcripts yet. It reads Claude Code and Codex sessions. "
                "Cursor chats write different stores by surface (classic jsonl, Agents jsonl, CLI jsonl/chats, "
                "Grok session sqlite, composer database). Use agt sessions transcript <id> to open the store "
                "the recorded kind wrote."
                if agent_type == "cursor"
                else f"Inspection does not read {agent_type} transcripts yet. It reads Claude Code and Codex sessions."
            ),
        }
    for kind in kinds:
        files = transcript_files(kind, session_id, claude_root=claude_root, codex_root=codex_root)
        if not files:
            continue
        if kind == "claude":
            return inspect_claude(session_id, files, prices)
        return inspect_codex(session_id, files, prices)
    return {
        "supported": False,
        "session_id": session_id,
        "agent_type": agent_type,
        "reason": "No transcript found for this session.",
    }
