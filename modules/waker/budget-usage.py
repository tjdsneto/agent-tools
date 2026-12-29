"""Combined account windows; each reader runs in a bounded, isolated process."""
import concurrent.futures
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import urllib.error
import urllib.request

TIMEOUT = 30
# `usage` waits longer than one request or an `available` check: starting an engine's CLI
# on a loaded machine alone can take 30 seconds. Callers must allow more than this.
USAGE_TIMEOUT = 60
# The credits request, and what a Gemini reader keeps back for it and for its own start:
# `agy usage` gets the rest of the reader's limit. Past that limit every account is lost.
AGY_CREDITS_TIMEOUT = 12
AGY_RESERVE = 18
UNREAD = {'error': 'unread'}


def failure(error):
    """Why a read failed, in a few words of our own. Never the exception's text: upstream
    errors may carry credentials or bodies."""
    if isinstance(error, urllib.error.URLError):
        error = error.reason if isinstance(error.reason, TimeoutError) else ConnectionError()
    if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)):
        return {'error': 'timed out'}
    if isinstance(error, ConnectionError):
        return {'error': 'no connection'}
    if isinstance(error, FileNotFoundError):
        return {'error': 'command not found'}
    if isinstance(error, subprocess.CalledProcessError):
        # 127 is the shell's own "command not found".
        return {'error': 'command not found' if error.returncode == 127
                else f'command failed (exit {error.returncode})'}
    if isinstance(error, (ValueError, LookupError, TypeError)):
        return {'error': 'unreadable answer'}
    if isinstance(error, OSError):
        return {'error': 'could not run'}
    return UNREAD.copy()


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError('invalid number')
    return value


def cursor_windows(data):
    plan = data['planUsage']
    message = data.get('displayMessage', '')
    if not isinstance(message, str):
        raise ValueError('invalid message')
    result = {
        'cycle_start': int(data['billingCycleStart']) // 1000,
        'cycle_end': int(data['billingCycleEnd']) // 1000,
        'total_pct': round(number(plan['totalPercentUsed']), 1),
        'auto_pct': round(number(plan['autoPercentUsed']), 1),
        'api_pct': round(number(plan['apiPercentUsed']), 1),
        'message': message,
    }
    match = re.search(r'\bused\s+(\d+(?:\.\d+)?)%', message, re.I)
    if match:
        result['included_pct'] = float(match[1])
    return result


def codex_windows(data):
    result = {}
    for source, target in [('primary', 'primary'), ('secondary', 'weekly')]:
        window = data['rateLimits'][source]
        for field, key in [('usedPercent', 'pct'), ('windowDurationMins', 'window_mins'), ('resetsAt', 'reset')]:
            result[f'{target}_{key}'] = number(window[field])
    return result


def gemini_windows(data):
    """Antigravity `agy usage --json`: model groups, each with remaining-fraction buckets."""
    if data.get('status') != 'SUCCESS':
        raise ValueError('usage failed')
    buckets = []
    for group in data['command']['data']['groups']:
        name = group['name']
        if not isinstance(name, str):
            raise ValueError('invalid group')
        for bucket in group['buckets']:
            window = bucket.get('window')
            if not isinstance(window, str):
                raise ValueError('invalid window')
            remaining = number(bucket['remaining_fraction'])
            # An untouched bucket has no reset time yet (agy sends ""): its window has not started.
            reset = bucket.get('reset_time') or None
            if reset is not None:
                reset = int(datetime.fromisoformat(reset.replace('Z', '+00:00')).timestamp())
            buckets.append({
                'group': name,
                'window': window,
                'used_pct': round(min(100.0, max(0.0, 100.0 * (1.0 - remaining))), 1),
                'reset': reset,
            })
    if not buckets:
        raise ValueError('missing buckets')
    return {'buckets': buckets}


NO_GEMINI_CREDITS = 'no credits info found'


def gemini_credits(data, directory=None, account=''):
    """`agy -p /credits --output-format json`: Google One AI credits, overflow past the weekly quota.

    None when the account has no credits (agy says so as an error). The balance is a whole
    number; the API gives no original grant, so "full" is a remembered high-water mark.
    agy gives the balance as command.data.remaining_credits; the tab-separated text reply
    (last whole number on a credits line) is the fallback when that field is missing.
    """
    if data.get('status') != 'SUCCESS':
        if NO_GEMINI_CREDITS in str(data.get('error', '')):
            return None
        raise ValueError('credits failed')
    total = None
    field = ((data.get('command') or {}).get('data') or {}).get('remaining_credits')
    if isinstance(field, int) and not isinstance(field, bool) and field >= 0:
        total = field
    for line in [] if total is not None else str(data.get('response', '')).splitlines():
        if 'credit' not in line.lower():
            continue
        numbers = re.findall(r'(?<![\d.])\d[\d,]*(?![\d.%])', line)
        if numbers:
            total = int(numbers[-1].replace(',', ''))
    if total is None:
        raise ValueError('missing balance')
    directory = Path(directory) if directory is not None else budget_cache_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    suffix = f'-{account}' if account else ''
    path = directory / f'gemini-credit-high{suffix}.json'
    high = total
    try:
        high = max(total, int(json.loads(path.read_text())['high']))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    path.write_text(json.dumps({'high': high}))
    return {'total': total, 'high': high}


def budget_cache_dir():
    return Path(os.environ.get('BUDGET_CACHE_DIR',
                               str(Path.home() / '.cache' / 'agent-tools' / 'budget')))


def deepseek_balance(data):
    """DeepSeek exposes prepaid credit, not Claude-style rate-limit windows."""
    if not isinstance(data.get('is_available'), bool):
        raise ValueError('invalid availability')
    infos = data.get('balance_infos')
    if not isinstance(infos, list) or not infos:
        raise ValueError('missing balance')
    preferred = None
    for entry in infos:
        if not isinstance(entry, dict):
            raise ValueError('invalid balance row')
        currency = entry.get('currency')
        total = entry.get('total_balance')
        if currency not in ('USD', 'CNY') or not isinstance(total, str) or not total.strip():
            raise ValueError('invalid balance row')
        # Reject non-numeric strings without accepting bools-as-numbers via float().
        amount = number(float(total))
        row = {
            'currency': currency,
            'total': round(amount, 2),
            'granted': round(number(float(entry['granted_balance'])), 2),
            'topped_up': round(number(float(entry['topped_up_balance'])), 2),
        }
        if preferred is None or currency == 'USD':
            preferred = row
    return {
        'available': data['is_available'],
        'currency': preferred['currency'],
        'total': preferred['total'],
        'granted': preferred['granted'],
        'topped_up': preferred['topped_up'],
    }


def deepseek_credit_budget(path=None):
    """Fixed USD/CNY ceiling for the credit bar; API has no original top-up amount.

    Order: DEEPSEEK_CREDIT_BUDGET env, then ~/.config/agent-tools/deepseek-credit-budget
    (or DEEPSEEK_CREDIT_BUDGET_FILE). Missing/invalid → None (high-water fallback).
    """
    raw = os.environ.get('DEEPSEEK_CREDIT_BUDGET', '').strip()
    if raw:
        try:
            value = number(float(raw))
            return value if value > 0 else None
        except ValueError:
            return None
    file_path = Path(path) if path is not None else Path(
        os.environ.get('DEEPSEEK_CREDIT_BUDGET_FILE',
                       str(Path.home() / '.config' / 'agent-tools' / 'deepseek-credit-budget')))
    try:
        text = file_path.read_text(encoding='utf-8').strip().splitlines()[0].strip()
        value = number(float(text))
        return value if value > 0 else None
    except (OSError, ValueError, IndexError):
        return None


def deepseek_credit_meter(row, directory=None, budget=None):
    """Attach used_pct / high for the Herdr credit bar.

    Prefer a configured fixed budget (what “full” means). The public balance API
    only returns remaining credit, not historical top-ups. If no budget is set,
    fall back to a remembered high-water mark of total.
    """
    if not isinstance(row, dict) or 'error' in row:
        return row
    total = number(row['total'])
    currency = row['currency']
    if currency not in ('USD', 'CNY'):
        raise ValueError('invalid currency')
    if budget is None:
        budget = deepseek_credit_budget()
    directory = Path(directory) if directory is not None else budget_cache_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / 'deepseek-credit-high.json'
    if budget is not None:
        # Top-ups above the configured budget expand the tank so the bar stays ≤100%.
        high = max(budget, total)
    else:
        high = total
        try:
            saved = json.loads(path.read_text())
            if saved.get('currency') == currency:
                high = max(total, number(float(saved['high'])))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        path.write_text(json.dumps({'currency': currency, 'high': round(high, 2)}))
    used = 0.0 if high <= 0 else round(100.0 * (1.0 - (total / high)), 1)
    if total <= 0 and high > 0:
        used = 100.0
    elif used < 0:
        used = 0.0
    elif used > 100:
        used = 100.0
    out = {**row, 'used_pct': used, 'high': round(high, 2)}
    if budget is not None:
        out['budget'] = round(budget, 2)
    return out


def _load_budget_env_file() -> None:
    """Pull DEEPSEEK_API_KEY from ~/.config/agent-tools/.env when the process env lacks it."""
    if os.environ.get('DEEPSEEK_API_KEY', '').strip():
        return
    path = Path(os.environ.get('BUDGET_ENV_FILE', Path.home() / '.config' / 'agent-tools' / '.env'))
    if not path.is_file():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        if key.strip() != 'DEEPSEEK_API_KEY':
            continue
        value = value.strip().strip('"').strip("'")
        if value:
            os.environ['DEEPSEEK_API_KEY'] = value
        return


def deepseek_token():
    """Same 1Password item as claude-deepseek; DEEPSEEK_API_KEY wins for tests/Hermes."""
    _load_budget_env_file()
    env = os.environ.get('DEEPSEEK_API_KEY', '').strip()
    if env:
        return env
    result = subprocess.run(
        ['op', 'read', 'op://Private/DeepSeek - API Key/credential', '--account', 'my.1password.com'],
        capture_output=True, text=True)
    if result.returncode or not result.stdout.strip():
        return None
    return result.stdout.strip()


def read_claude():
    result = subprocess.run([str(Path(__file__).with_name('claude-budget')), '_usage-snapshot'],
                            capture_output=True, text=True, check=True)
    fields = dict(line.split('=', 1) for line in result.stdout.splitlines())
    out = {'week_family': fields.get('week_family') or ''}
    for key in ['session_pct', 'session_reset', 'week_pct', 'week_reset']:
        raw = (fields.get(key) or '').strip()
        # /usage sometimes omits a reset time (empty) when a window is idle at 0%.
        out[key] = int(raw) if raw else 0
    if not out['week_family']:
        # A signed-out claude exits 0 and prints session costs with no windows.
        return {'error': 'no limits reported'}
    return out


def read_cursor():
    login = subprocess.run(['security', 'find-generic-password', '-a', 'cursor-user',
                            '-s', 'cursor-access-token', '-w'], capture_output=True, text=True)
    if login.returncode or not login.stdout.strip():
        return {'error': 'no login'}
    request = urllib.request.Request(
        'https://api2.cursor.sh/aiserver.v1.DashboardService/GetCurrentPeriodUsage',
        data=b'{}', headers={'Authorization': 'Bearer ' + login.stdout.strip(),
                            'Content-Type': 'application/json', 'Connect-Protocol-Version': '1'})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return cursor_windows(json.load(response))
    except urllib.error.HTTPError as error:
        return {'error': f'http {error.code}'}


def read_codex():
    process = subprocess.Popen([os.environ.get('CODEX_BIN', 'codex'), 'app-server', '--listen', 'stdio://'],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True)
    def send(value):
        process.stdin.write(json.dumps(value) + '\n')
        process.stdin.flush()

    def reply(request_id):
        for line in process.stdout:
            value = json.loads(line)
            if value.get('id') == request_id:
                return value['result']
        raise ValueError('missing reply')

    try:
        send({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
              'params': {'clientInfo': {'name': 'agt-budget', 'version': '1'}}})
        reply(1)
        send({'jsonrpc': '2.0', 'method': 'initialized'})
        send({'jsonrpc': '2.0', 'id': 2, 'method': 'account/rateLimits/read'})
        return codex_windows(reply(2))
    finally:
        process.kill()
        process.wait()
        process.stdin.close()
        process.stdout.close()


def read_deepseek():
    token = deepseek_token()
    if not token:
        return {'error': 'no key'}
    request = urllib.request.Request(
        'https://api.deepseek.com/user/balance',
        headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return deepseek_credit_meter(deepseek_balance(json.load(response)))
    except urllib.error.HTTPError as error:
        return {'error': f'http {error.code}'}


def agy_bin():
    """Antigravity CLI; herdr's exec PATH may lack ~/.local/bin."""
    return (os.environ.get('AGY_BIN') or shutil.which('agy')
            or str(Path.home() / '.local' / 'bin' / 'agy'))


def gemini_accounts(path=None):
    """Gemini (Antigravity) accounts as (name, command) pairs.

    agy reads one Google login, so a second account runs through its own wrapper
    (e.g. `am-agy`). ~/.config/agent-tools/gemini-accounts (or GEMINI_ACCOUNTS_FILE)
    lists one `name command` per line; # starts a comment. Missing or empty: plain agy,
    unnamed.
    """
    file_path = Path(path) if path is not None else Path(
        os.environ.get('GEMINI_ACCOUNTS_FILE',
                       str(Path.home() / '.config' / 'agent-tools' / 'gemini-accounts')))
    accounts = []
    try:
        lines = file_path.read_text(encoding='utf-8').splitlines()
    except OSError:
        lines = []
    for line in lines:
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 2 or not re.fullmatch(r'[A-Za-z0-9_-]+', parts[0]):
            continue
        accounts.append((parts[0], parts[1]))
    return accounts or [('', 'agy')]


def account_bin(command):
    if command == 'agy':
        return agy_bin()
    return shutil.which(command) or command


def agy_json(command, *args, timeout):
    result = subprocess.run([account_bin(command), *args], capture_output=True, text=True,
                            stdin=subprocess.DEVNULL, timeout=timeout)
    if 'sign in' in (result.stdout + result.stderr).lower() and '{' not in result.stdout:
        raise SignedOut()
    try:
        return result.returncode, json.loads(result.stdout)
    except ValueError:
        # A notice line (update banner) may precede the JSON line.
        return result.returncode, json.loads(
            [row for row in result.stdout.splitlines() if row.strip()][-1])


class SignedOut(Exception):
    pass


def read_gemini_account(name, command, timeout):
    out = {'name': name}
    try:
        code, data = agy_json(command, 'usage', '--json', timeout=timeout)
        if code:
            raise ValueError('usage failed')
        out.update(gemini_windows(data))
    except SignedOut:
        return {**out, 'error': 'signed out'}
    except Exception as error:
        return {**out, **failure(error)}
    try:
        # /credits exits non-zero for "no credits"; the JSON still says why.
        out['credits'] = gemini_credits(
            agy_json(command, '-p', '/credits', '--output-format', 'json',
                     timeout=AGY_CREDITS_TIMEOUT)[1], account=name)
    except Exception as error:
        # Credits are overflow: an unread balance must not hide the weekly quota.
        out['credits'] = failure(error)
    return out


def read_gemini(limit=TIMEOUT):
    """Every account in gemini-accounts, each read on its own; one failing keeps the rest.
    `limit` is how long this whole reader may take."""
    accounts = gemini_accounts()
    timeout = max(1, limit - AGY_RESERVE)
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(accounts)) as pool:
        rows = list(pool.map(lambda pair: read_gemini_account(*pair, timeout), accounts))
    return {'accounts': rows}


def bounded_read(engine, timeout=TIMEOUT):
    process = subprocess.Popen([sys.executable, __file__, engine, str(timeout)], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True, start_new_session=True)
    try:
        output, _ = process.communicate(timeout=timeout)
        return json.loads(output) if process.returncode == 0 else {'error': 'reader crashed'}
    except subprocess.TimeoutExpired:
        # Let the worker reap its server before killing any remaining descendants.
        process.terminate()
        try:
            process.communicate(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        return {'error': 'timed out'}
    except ValueError:
        return {'error': 'reader crashed'}
    finally:
        # Also stop descendants (Claude snapshot, Codex server, agy) after a timeout.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            # Nothing left to stop. macOS says EPERM when the group holds only processes
            # that died and were not reaped yet.
            pass
        process.communicate()


def isolated_read(engine):
    """A reader that cannot even start (no free process on a busy machine) fails alone."""
    try:
        return bounded_read(engine, timeout=USAGE_TIMEOUT)
    except Exception as error:
        return failure(error)


def main():
    if len(sys.argv) > 1:
        def timed_out(signum, frame):
            raise TimeoutError()
        signal.signal(signal.SIGTERM, timed_out)
        limit = float(sys.argv[2]) if len(sys.argv) > 2 else TIMEOUT
        try:
            value = {'claude': read_claude, 'cursor': read_cursor, 'codex': read_codex,
                     'deepseek': read_deepseek, 'gemini': lambda: read_gemini(limit)}[sys.argv[1]]()
        except Exception as error:
            value = failure(error)
    else:
        engines = ['claude', 'cursor', 'codex', 'deepseek', 'gemini']
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(engines)) as pool:
            value = dict(zip(engines, pool.map(isolated_read, engines)))
    print(json.dumps(value, allow_nan=False))


if __name__ == '__main__':
    main()
