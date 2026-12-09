"""`available` answer for Codex, Cursor, and Antigravity (agy) from one bounded usage read.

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


def window_answer(windows):
    """Evaluate (used_pct, reset) pairs against LIMIT; unknown if any pct is invalid."""
    checked = [(pct(value), reset) for value, reset in windows]
    if any(value is None for value, _ in checked):
        return 'unknown', None
    over = [reset for value, reset in checked if value >= LIMIT]
    if not over:
        return 'available', None
    resets = [epoch(reset) for reset in over]
    # Free again only when every spent window has reset.
    return 'unavailable', None if None in resets else max(resets)


def codex_answer(snap):
    """Both the 5-hour and the weekly window apply to every Codex model."""
    return window_answer(
        (snap.get(f'{name}_pct'), snap.get(f'{name}_reset')) for name in ('primary', 'weekly'))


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


def agy_group(model):
    """Map an Antigravity model id to its quota group, or None when unrecognized."""
    model = model.strip().lower()
    if not model or model == 'gemini' or model.startswith('gemini-'):
        return 'Gemini Models'
    if model.startswith(('claude-', 'gpt-')) or model in ('claude', 'gpt', 'opus', 'sonnet', 'haiku'):
        return 'Claude and GPT models'
    return None


def agy_account_name(usage):
    """Return the account name plain `agy` uses, or None when no account runs `agy`."""
    for name, command in usage.gemini_accounts():
        if Path(command).name == 'agy':
            return name
    return None


def agy_answer(snap, model, account=None):
    """5h and weekly buckets for the model's Antigravity group on the plain-agy account."""
    group = agy_group(model)
    if group is None:
        return 'unknown', None
    accounts = snap.get('accounts')
    if not isinstance(accounts, list) or not accounts:
        return 'unknown', None
    if account is None:
        # When the accounts file isn't provided, match the unnamed account or the first row.
        row = next((r for r in accounts if isinstance(r, dict) and r.get('name') == ''), accounts[0])
    else:
        row = next((r for r in accounts if isinstance(r, dict) and r.get('name') == account), None)
    if not isinstance(row, dict) or 'error' in row:
        return 'unknown', None
    buckets = row.get('buckets')
    if not isinstance(buckets, list):
        return 'unknown', None
    relevant = [b for b in buckets if isinstance(b, dict)
                and b.get('group') == group and b.get('window') in ('5h', 'weekly')]
    if not relevant:
        return 'unknown', None
    return window_answer((b.get('used_pct'), b.get('reset')) for b in relevant)


def answer(engine, model, snap, account=None):
    if not isinstance(snap, dict) or 'error' in snap:
        return 'unknown', None
    if engine == 'codex':
        return codex_answer(snap)
    if engine == 'cursor':
        return cursor_answer(snap, model.lower())
    if engine in ('agy', 'antigravity'):
        return agy_answer(snap, model, account=account)
    return 'unknown', None


def main():
    engine = sys.argv[1]
    model = sys.argv[2] if len(sys.argv) > 2 else ''
    if engine in ('codex', 'cursor'):
        word, reset = answer(engine, model, usage_module().bounded_read(engine))
    elif engine in ('agy', 'antigravity'):
        usage = usage_module()
        account = agy_account_name(usage)
        if account is None:
            print('unknown')
            return
        word, reset = answer(engine, model, usage.bounded_read('gemini'), account=account)
    else:
        print('unknown')
        return
    print(word)
    if word == 'unavailable' and reset is not None:
        print(f'reset={reset}')


if __name__ == '__main__':
    main()
