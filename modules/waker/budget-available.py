"""`available` answer for Codex and Cursor from one bounded usage read.

Prints `available`, `unavailable` (plus `reset=<epoch>` when known) or `unknown`.
Claude and DeepSeek are answered in claude-budget itself.
"""
import importlib.util
from pathlib import Path
import re
import sys

LIMIT = 88


def usage_module():
    spec = importlib.util.spec_from_file_location('budget_usage', Path(__file__).with_name('budget-usage.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pct(value):
    """A usage percent in 0..100, or None when the reader gave something else."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
        return None
    return value


def epoch(value):
    """A positive reset time in whole seconds, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < 1e11:
        return None
    return int(value)


def codex_answer(snap):
    """Both the 5-hour and the weekly window apply to every Codex model."""
    windows = [(pct(snap.get(f'{name}_pct')), snap.get(f'{name}_reset')) for name in ('primary', 'weekly')]
    if any(value is None for value, _ in windows):
        return 'unknown', None
    over = [reset for value, reset in windows if value >= LIMIT]
    if not over:
        return 'available', None
    resets = [epoch(reset) for reset in over]
    # The engine frees up only when every window that is over has reset.
    return 'unavailable', None if None in resets else max(resets)


def cursor_answer(snap, model):
    """A billing cycle, not rate windows: `auto` reads auto_pct, other models api_pct."""
    model = model or 'auto'
    total = pct(snap.get('total_pct'))
    used = pct(snap.get('auto_pct' if model == 'auto' else 'api_pct'))
    message = snap.get('message')
    if total is None or used is None or not isinstance(message, str):
        return 'unknown', None
    reset = epoch(snap.get('cycle_end'))
    # A limit sentence ("You've hit your usage limit") or a spent plan blocks every model.
    if total >= 100 or re.search(r'\blimit\b', message, re.I) or used >= LIMIT:
        return 'unavailable', reset
    return 'available', None


def answer(engine, model, snap):
    if not isinstance(snap, dict) or 'error' in snap:
        return 'unknown', None
    if engine == 'codex':
        return codex_answer(snap)
    if engine == 'cursor':
        return cursor_answer(snap, model.lower())
    return 'unknown', None


def main():
    engine = sys.argv[1]
    model = sys.argv[2] if len(sys.argv) > 2 else ''
    if engine not in ('codex', 'cursor'):
        print('unknown')
        return
    word, reset = answer(engine, model, usage_module().bounded_read(engine))
    print(word)
    if word == 'unavailable' and reset is not None:
        print(f'reset={reset}')


if __name__ == '__main__':
    main()
