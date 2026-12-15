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
_CODEX_SKILL_LINE_RE = re.compile(r"(?m)^- (.+?): .*\(file: ([^)]*SKILL\.md)\)\s*$")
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
        self.tools_by_id: dict[str, dict[str, Any]] = {}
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

    def new_turn(self, ts: str | None, prompt: str, kind: str = "prompt") -> None:
        self.turns.append(self._turn(len(self.turns), ts, _clip(prompt, _PROMPT_MAX), kind))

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

    def load(self, name: str, how: str, ts: str | None, detail: str = "") -> None:
        name = name.strip()
        if not name:
            return
        self.loads.append({"name": name, "how": how, "turn": self.turn["turn"], "ts": ts, "detail": _clip(detail, 160)})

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
        })

    def add_available(self, names: Iterable[str]) -> None:
        current = list(self.available or [])
        for name in names:
            if isinstance(name, str) and name and name not in current:
                current.append(name)
        self.available = current

    def _match_injected_skills(self) -> None:
        for injection in self.injections:
            text = injection.pop("_text", "")
            injection["skills"] = detect_injected_skills(text, self.available)
            for skill in injection["skills"]:
                self.loads.append({
                    "name": skill,
                    "how": "hook",
                    "turn": injection["turn"],
                    "ts": injection["ts"],
                    "detail": _clip(injection["hook"], 160),
                })
        self.loads.sort(key=lambda load: (load["turn"], load["ts"] or ""))

    def result(self, agent_type: str, session_id: str, files: list[Path]) -> dict[str, Any]:
        self._match_injected_skills()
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
    found: list[str] = []

    def add(name: str) -> None:
        # "superpowers:x" and its frontmatter "x" are one skill.
        if name and not _name_loaded(name, set(found)):
            found.append(name)

    for match in _HOOK_SKILL_RE.finditer(text):
        add(match.group(1))
    for match in _FRONTMATTER_NAME_RE.finditer(text):
        add(match.group(1))
    if available:
        by_short: dict[str, str] = {}
        for name in available:
            by_short.setdefault(name.lower(), name)
            by_short.setdefault(name.split(":")[-1].lower(), name)
        for match in _HEADING_RE.finditer(text):
            token = match.group(1).lower().rstrip(":")
            hit = by_short.get(token)
            if hit:
                add(hit)
    return found


def _skill_from_path(text: str, files: dict[str, str] | None = None) -> list[str]:
    names = []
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
        if name not in names:
            names.append(name)
    return names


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
                    if not isinstance(block, dict) or block.get("type") != "tool_use":
                        continue
                    tid = str(block.get("id") or "")
                    if tid and tid in tool_ids:
                        continue
                    tool_ids.add(tid)
                    name = block.get("name") or "?"
                    data = block.get("input") or {}
                    b.add_tool(step, tid, name, _claude_tool_detail(name, data))
                    _claude_skill_from_tool(b, name, data, ts)
    return b.result("claude", session_id, files)


def _claude_attachment(b: _Builder, att: dict[str, Any], ts: str | None) -> None:
    kind = att.get("type")
    if kind == "skill_listing":
        names = att.get("names")
        if isinstance(names, list):
            b.add_available(names)
    elif kind == "hook_additional_context":
        text = _block_text(att.get("content"))
        if text:
            b.inject(ts, att.get("hookName") or "hook", att.get("hookEvent") or "", text)
    elif kind == "queued_command" and att.get("humanTurn") is not False:
        prompt = att.get("prompt")
        if isinstance(prompt, str) and prompt.strip():
            b.new_turn(att.get("timestamp") or ts, prompt, "queued")
    elif kind == "hook_success":
        text = att.get("content")
        if isinstance(text, str) and text.strip():
            b.inject(ts, att.get("hookName") or "hook", att.get("hookEvent") or "", text)


def _claude_user(b: _Builder, event: dict[str, Any], ts: str | None, seen_prompts: set[str]) -> None:
    invoked = event.get("invokedSkill")
    if isinstance(invoked, dict) and invoked.get("name") and not event.get("sourceToolUseID"):
        b.load(invoked["name"], "slash", ts, invoked.get("path") or "")
    content = (event.get("message") or {}).get("content")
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


def _claude_skill_from_tool(b: _Builder, name: str, data: Any, ts: str | None) -> None:
    if not isinstance(data, dict):
        return
    if name == "Skill" and isinstance(data.get("skill"), str):
        b.load(data["skill"], "model", ts, data.get("args") or "")
        return
    target = ""
    if name == "Read":
        target = str(data.get("file_path") or "")
    elif name == "Bash":
        target = str(data.get("command") or "")
    if "SKILL.md" in target:
        for skill in _skill_from_path(target):
            b.load(skill, "file_read", ts, target)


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
            elif ptype == "message" and payload.get("role") == "developer":
                text = _block_text(payload.get("content"))
                if "<skills_instructions>" in text:
                    found = _CODEX_SKILL_LINE_RE.findall(text)
                    b.add_available(name.strip() for name, _ in found)
                    for name, file_path in found:
                        skill_files.setdefault(file_path.strip(), name.strip())
            elif ptype in ("function_call", "custom_tool_call"):
                text, detail = _codex_arguments(payload)
                name = payload.get("name") or "?"
                pending.append((payload.get("call_id") or payload.get("id"), name, detail))
                if "SKILL.md" in text:
                    for skill in _skill_from_path(text, skill_files):
                        b.load(skill, "file_read", ts, detail)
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
            "reason": f"Inspection does not read {agent_type} transcripts yet. It reads Claude Code and Codex sessions.",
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
