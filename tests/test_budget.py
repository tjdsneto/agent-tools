"""Offline CLI contract tests; the usage reader is a counting executable stub."""
import concurrent.futures
import contextlib
from datetime import datetime
import json
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = (ROOT / 'tests/fixtures/budget/fable.txt').read_text()


class BudgetTests(unittest.TestCase):
    def setUp(self):
        (ROOT / 'tmp').mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / 'tmp')
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.raw = self.path / 'usage'
        self.raw.write_text(FIXTURE)
        self.count = self.path / 'reads'
        stub = self.path / 'claude'
        stub.write_text('#!/bin/bash\n[ "$*" = "-p /usage --no-session-persistence" ] || exit 9\necho read >> "$READS"\ncat "$USAGE"\nexit "${READER_EXIT:-0}"\n')
        stub.chmod(0o755)
        self.env = dict(os.environ, CLAUDE_BIN=str(stub), READS=str(self.count),
                        USAGE=str(self.raw), BUDGET_CACHE_DIR=str(self.path / 'cache'),
                        # Skip ~/.config/agent-tools/.env so fixture op-read stays authoritative.
                        BUDGET_ENV_FILE=str(self.path / 'no-budget.env'),
                        # Fixed $10 credit ceiling for DeepSeek bar tests.
                        DEEPSEEK_CREDIT_BUDGET='10',
                        DEEPSEEK_CREDIT_BUDGET_FILE=str(self.path / 'no-deepseek-budget'))

        self.env['PYTHONPATH'] = str(ROOT / 'tests/fixtures/budget')
        self.env['BUDGET_FIXTURES'] = str(ROOT / 'tests/fixtures/budget')
        codex = self.path / 'codex'
        codex.write_text("""#!/usr/bin/env python3
from datetime import datetime
import json, os, pathlib, sys, time
assert sys.argv[1:] == ['app-server', '--listen', 'stdio://']
pathlib.Path(os.environ['CODEX_PID']).write_text(str(os.getpid()))
for line in sys.stdin:
    request = json.loads(line)
    method = request['method']
    with open(os.environ['CODEX_CALLS'], 'a') as log:
        log.write(method + '\\n')
    if os.environ.get('CODEX_HANG'):
        time.sleep(60)
    if method == 'initialize':
        assert request['params']['clientInfo']['name'] == 'agt-budget'
        print(json.dumps({'id': 1, 'result': {}}), flush=True)
    elif method == 'account/rateLimits/read':
        if os.environ.get('CODEX_FAIL'):
            print(json.dumps({'id': 2, 'error': {'message': 'private body'}}), flush=True)
        else:
            fixture = os.environ.get('CODEX_FIXTURE') or pathlib.Path(os.environ['BUDGET_FIXTURES']) / 'codex.json'
            value = json.loads(pathlib.Path(fixture).read_text())
            print(json.dumps({'method': 'notification'}), flush=True)
            print(json.dumps({'id': 2, 'result': value}), flush=True)
        time.sleep(60)
""")
        codex.chmod(0o755)
        self.env.update(CODEX_BIN=str(codex), CODEX_PID=str(self.path / 'codex-pid'),
                        CODEX_CALLS=str(self.path / 'codex-calls'),
                        CURSOR_CALLS=str(self.path / 'cursor-calls'),
                        DEEPSEEK_CALLS=str(self.path / 'deepseek-calls'))
        agy = self.path / 'agy'
        agy.write_text('#!/bin/bash\necho "$*" >> "$GEMINI_CALLS"\n'
                       'if [ "$*" = "-p /credits --output-format json" ]; then\n'
                       '  [ -n "$GEMINI_CREDITS_FAIL" ] && { echo "private body"; exit 1; }\n'
                       '  cat "${GEMINI_CREDITS_FIXTURE:-$BUDGET_FIXTURES/gemini-no-credits.json}"; exit 1\nfi\n'
                       '[ "$*" = "usage --json" ] || exit 9\n'
                       '[ -n "$GEMINI_FAIL" ] && { echo "private body" >&2; exit 1; }\n'
                       'cat "${GEMINI_FIXTURE:-$BUDGET_FIXTURES/gemini.json}"\n')
        agy.chmod(0o755)
        self.env.update(AGY_BIN=str(agy), GEMINI_CALLS=str(self.path / 'gemini-calls'),
                        # Skip ~/.config/agent-tools/gemini-accounts: one unnamed agy account.
                        GEMINI_ACCOUNTS_FILE=str(self.path / 'no-gemini-accounts'))
        # Prefer the fixture key path over any real shell DEEPSEEK_API_KEY.
        self.env.pop('DEEPSEEK_API_KEY', None)

    def cli(self, *args):
        return subprocess.run([str(ROOT / 'agt/agt'), 'budget', *args],
                              env=self.env, text=True, capture_output=True)

    def answer(self, model='fable', engine='claude'):
        result = self.cli('available', '--engine', engine, '--model', model)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip().splitlines()

    def available(self, model='fable', engine='claude'):
        return self.answer(model, engine)[0]

    def reset(self, epoch):
        return subprocess.check_output(['date', '-r', epoch, '+%m-%d %H:%M'], text=True).strip()

    def snapshot(self, name, value):
        path = self.path / name
        path.write_text(json.dumps(value))
        return str(path)

    def codex(self, primary, weekly):
        value = json.loads((ROOT / 'tests/fixtures/budget/codex.json').read_text())
        value['rateLimits']['primary']['usedPercent'] = primary
        value['rateLimits']['secondary']['usedPercent'] = weekly
        self.env['CODEX_FIXTURE'] = self.snapshot('codex.json', value)

    def cursor(self, total, auto, api, message="You've used 64% of your included usage"):
        value = json.loads((ROOT / 'tests/fixtures/budget/cursor.json').read_text())
        value['planUsage'] = {'totalPercentUsed': total, 'autoPercentUsed': auto, 'apiPercentUsed': api}
        value['displayMessage'] = message
        self.env['CURSOR_FIXTURE'] = self.snapshot('cursor.json', value)

    def gemini(self, *, gemini_weekly=0.0, gemini_5h=0.0, claude_weekly=0.0, claude_5h=0.0,
               gemini_weekly_reset='2026-12-16T13:17:18Z', gemini_5h_reset='2026-12-09T18:17:18Z',
               claude_weekly_reset='', claude_5h_reset=''):
        value = json.loads((ROOT / 'tests/fixtures/budget/gemini-pro.json').read_text())
        groups = {g['name']: g['buckets'] for g in value['command']['data']['groups']}
        updates = {
            ('Gemini Models', 'weekly'): (gemini_weekly, gemini_weekly_reset),
            ('Gemini Models', '5h'): (gemini_5h, gemini_5h_reset),
            ('Claude and GPT models', 'weekly'): (claude_weekly, claude_weekly_reset),
            ('Claude and GPT models', '5h'): (claude_5h, claude_5h_reset),
        }
        for group_name, buckets in groups.items():
            for bucket in buckets:
                used_pct, reset_time = updates[(group_name, bucket['window'])]
                bucket['remaining_fraction'] = round(1.0 - used_pct / 100.0, 4)
                bucket['reset_time'] = reset_time
        self.env['GEMINI_FIXTURE'] = self.snapshot('gemini-pro-case.json', value)
        return {k: (int(datetime.fromisoformat(r.replace('Z', '+00:00')).timestamp()) if r else None)
                for k, (_, r) in updates.items()}

    def test_matching_family_and_versioned_model(self):
        self.assertEqual(self.available(), 'available')
        self.assertEqual(self.available('claude-fable-4-5'), 'available')

    def test_other_claude_models_follow_the_session_window(self):
        for model in ('opus', 'claude-opus-5-5', 'sonnet', 'claude-sonnet-5-5', 'haiku', 'opus[1m]'):
            with self.subTest(model=model):
                self.assertEqual(self.answer(model), ['available'])

    def test_codex_reads_both_windows(self):
        self.assertEqual(self.answer('gpt-6.2-sol', 'codex'), ['available'])
        # The model does not change the Codex answer: the engine alone is enough.
        self.assertEqual(self.cli('available', '--engine', 'codex').stdout.strip().splitlines(), ['available'])
        self.assertFalse(self.count.exists())
        self.assertFalse((self.path / 'cursor-calls').exists())
        self.codex(88, 34)
        self.assertEqual(self.answer('gpt-6-astra', 'codex'), ['unavailable', 'reset=1795798800'])
        self.codex(12, 100)
        self.assertEqual(self.answer('gpt-6.2-sol', 'codex'), ['unavailable', 'reset=1796256000'])
        # Both over: free only after the later of the two resets.
        self.codex(95, 90)
        self.assertEqual(self.answer('gpt-6.2-sol', 'codex'), ['unavailable', 'reset=1796256000'])
        self.codex(87.9, 87)
        self.assertEqual(self.answer('gpt-6.2-sol', 'codex'), ['available'])

    def test_codex_unreadable_is_unknown(self):
        self.env['CODEX_FAIL'] = '1'
        self.assertEqual(self.answer('gpt-6.2-sol', 'codex'), ['unknown'])
        del self.env['CODEX_FAIL']
        self.codex(101, 10)
        self.assertEqual(self.answer('gpt-6.2-sol', 'codex'), ['unknown'])

    def test_cursor_billing_cycle(self):
        self.assertEqual(self.answer('auto', 'cursor'), ['available'])
        self.assertEqual(self.cli('available', '--engine', 'cursor').stdout.strip().splitlines(), ['available'])
        self.assertFalse(self.count.exists())
        self.assertFalse((self.path / 'codex-calls').exists())
        self.cursor(100, 100, 40, "You've hit your usage limit")
        self.assertEqual(self.answer('auto', 'cursor'), ['unavailable', 'reset=1796083200'])
        self.assertEqual(self.answer('claude-opus-5-5', 'cursor'), ['unavailable', 'reset=1796083200'])
        # A limit sentence alone blocks every model.
        self.cursor(50, 10, 10, "You've hit your usage limit")
        self.assertEqual(self.available('auto', 'cursor'), 'unavailable')
        # `auto` reads auto_pct, any other model api_pct.
        self.cursor(60, 90, 20)
        self.assertEqual(self.available('auto', 'cursor'), 'unavailable')
        self.assertEqual(self.available('gpt-6.2-sol', 'cursor'), 'available')
        self.cursor(60, 20, 88)
        self.assertEqual(self.available('auto', 'cursor'), 'available')
        self.assertEqual(self.available('gpt-6.2-sol', 'cursor'), 'unavailable')

    def test_cursor_unreadable_is_unknown(self):
        for flag in ('NO_LOGIN', 'HTTP_ERROR', 'CURSOR_FAIL'):
            with self.subTest(flag=flag):
                self.env[flag] = '1'
                self.assertEqual(self.answer('auto', 'cursor'), ['unknown'])
                del self.env[flag]

    def test_unsupported_engine_is_unknown(self):
        self.assertEqual(self.answer('gemini-3', 'gemini'), ['unknown'])
        self.assertFalse(self.count.exists())

    def test_agy_reads_gemini_and_claude_gpt_groups(self):
        # Single-group fixture (weekly only, 5.7% used) reads available for Gemini models.
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'agy'), ['available'])
        self.assertEqual(self.cli('available', '--engine', 'agy').stdout.strip().splitlines(), ['available'])
        self.assertFalse(self.count.exists())
        # Single-group fixture lacks Claude and GPT models → unknown for Claude/GPT models.
        self.assertEqual(self.answer('claude-opus-5-5-high', 'agy'), ['unknown'])

        # Pro fixture: Gemini Models and Claude and GPT models are gated independently.
        resets = self.gemini(gemini_weekly=87.9, gemini_5h=87.9, claude_weekly=0.0, claude_5h=0.0)
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'agy'), ['available'])
        self.assertEqual(self.answer('claude-opus-5-5-high', 'agy'), ['available'])
        self.assertEqual(self.answer('gpt-5', 'agy'), ['available'])

        # Spent 5h Gemini bucket → unavailable + 5h reset; Claude/GPT stays available.
        resets = self.gemini(gemini_weekly=10.0, gemini_5h=88.0)
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'agy'),
                         ['unavailable', f"reset={resets[('Gemini Models', '5h')]}"])
        self.assertEqual(self.answer('claude-opus-5-5-high', 'agy'), ['available'])

        # Spent weekly Gemini bucket → unavailable + weekly reset.
        resets = self.gemini(gemini_weekly=95.0, gemini_5h=10.0)
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'agy'),
                         ['unavailable', f"reset={resets[('Gemini Models', 'weekly')]}"])

        # Both spent → later reset.
        resets = self.gemini(gemini_weekly=95.0, gemini_5h=90.0)
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'agy'),
                         ['unavailable', f"reset={resets[('Gemini Models', 'weekly')]}"])

        # Spent Claude/GPT bucket → unavailable for Claude & GPT, while Gemini stays available.
        resets = self.gemini(gemini_weekly=5.0, gemini_5h=5.0, claude_5h=88.0,
                             claude_5h_reset='2026-12-09T19:00:00Z')
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'agy'), ['available'])
        self.assertEqual(self.answer('claude-opus-5-5-high', 'agy'),
                         ['unavailable', f"reset={resets[('Claude and GPT models', '5h')]}"])
        self.assertEqual(self.answer('gpt-4o', 'agy'),
                         ['unavailable', f"reset={resets[('Claude and GPT models', '5h')]}"])
        # Unrecognized model → unknown.
        self.assertEqual(self.answer('llama-3', 'agy'), ['unknown'])

    def test_antigravity_alias_matches_agy(self):
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'antigravity'),
                         self.answer('gemini-4-hydrogen-high', 'agy'))
        resets = self.gemini(gemini_weekly=92.0, gemini_5h=10.0)
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'antigravity'),
                         ['unavailable', f"reset={resets[('Gemini Models', 'weekly')]}"])
        self.assertEqual(self.answer('claude-opus-5-5-high', 'antigravity'), ['available'])

    def test_agy_accounts_and_unreadable_snapshot_handling(self):
        self.env['GEMINI_FAIL'] = '1'
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'agy'), ['unknown'])
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'antigravity'), ['unknown'])
        del self.env['GEMINI_FAIL']

        # Plain `agy` account is selected even when listed second, ignoring signed-out AM account.
        am_signed_out = self.path / 'am-agy'
        am_signed_out.write_text('#!/bin/bash\necho "Error: Please sign in to view account usage."\nexit 1\n')
        am_signed_out.chmod(0o755)
        accounts = self.path / 'gemini-accounts'
        accounts.write_text(f'AM {am_signed_out}\npersonal agy\n')
        self.env['GEMINI_ACCOUNTS_FILE'] = str(accounts)
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'agy'), ['available'])

        # Missing `agy` account in gemini-accounts → unknown (never borrows another account).
        am_ok = self.path / 'am-agy-ok'
        am_ok.write_text(Path(self.env['AGY_BIN']).read_text())
        am_ok.chmod(0o755)
        accounts.write_text(f'AM {am_ok}\n')
        self.assertEqual(self.answer('gemini-4-hydrogen-high', 'agy'), ['unknown'])

        # Direct agy_answer edge cases: missing account row, missing percent, invalid snapshot.
        spec = importlib.util.spec_from_file_location('budget_available', ROOT / 'modules/waker/budget-available.py')
        available_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(available_mod)
        self.assertEqual(available_mod.answer('agy', 'gemini-4-hydrogen-high', {'accounts': []}), ('unknown', None))
        self.assertEqual(available_mod.answer('agy', 'gemini-4-hydrogen-high', {
            'accounts': [{'name': 'AM', 'buckets': [{'group': 'Gemini Models', 'window': 'weekly', 'used_pct': 0.0}]}]
        }, account='personal'), ('unknown', None))
        self.assertEqual(available_mod.answer('agy', 'gemini-4-hydrogen-high', {
            'accounts': [{'name': '', 'buckets': [{'group': 'Gemini Models', 'window': 'weekly', 'used_pct': None}]}]
        }), ('unknown', None))

    def test_deepseek_available_from_balance(self):
        self.assertEqual(self.available('deepseek-flash', 'deepseek'), 'available')
        self.assertFalse(self.count.exists())
        self.assertTrue((self.path / 'deepseek-calls').exists())

    def test_session_exhaustion(self):
        self.raw.write_text(FIXTURE.replace('12%', '88%'))
        for model in ('fable', 'opus', 'claude-sonnet-5-5'):
            with self.subTest(model=model):
                word, reset = self.answer(model)
                self.assertEqual(word, 'unavailable')
                self.assertEqual(self.reset(reset.removeprefix('reset=')), '11-27 13:10')

    def test_week_exhaustion(self):
        self.raw.write_text(FIXTURE.replace('24%', '100%'))
        word, reset = self.answer()
        self.assertEqual(word, 'unavailable')
        self.assertEqual(self.reset(reset.removeprefix('reset=')), '11-29 06:00')
        self.assertEqual(self.answer('claude-fable-4-5')[0], 'unavailable')
        self.assertEqual(self.answer('opus'), ['available'])

    def test_both_windows_over_resets_at_the_later(self):
        self.raw.write_text(FIXTURE.replace('12%', '95%').replace('24%', '90%'))
        word, reset = self.answer()
        self.assertEqual(self.reset(reset.removeprefix('reset=')), '11-29 06:00')
        self.assertEqual(self.reset(self.answer('opus')[1].removeprefix('reset=')), '11-27 13:10')

    def test_unavailable_without_a_reset_time(self):
        self.raw.write_text('Current session: 90% used\nCurrent week (Fable): 24% used\n')
        self.assertEqual(self.answer('opus'), ['unavailable'])

    def test_missing_or_invalid_windows(self):
        # (raw usage, Fable answer, Opus answer): Opus needs only the session reading.
        cases = [('', 'unknown', 'unknown'),
                 ('Current session: 12%', 'unknown', 'available'),
                 (FIXTURE.replace('12%', '101%'), 'unknown', 'unknown'),
                 (FIXTURE.replace('24%', '101%'), 'unknown', 'available')]
        for index, (raw, fable, opus) in enumerate(cases):
            with self.subTest(raw=raw):
                self.raw.write_text(raw)
                self.env['BUDGET_CACHE_DIR'] = str(self.path / f'cache{index}')
                self.assertEqual(self.answer(), [fable])
                self.assertEqual(self.answer('opus'), [opus])

    def test_failed_reader_is_unknown(self):
        self.env['READER_EXIT'] = '1'
        self.assertEqual(self.available(), 'unknown')

    def test_shared_cache_across_concurrent_and_sequential_calls(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(lambda _: self.available(), range(4))), ['available'] * 4)
        self.assertEqual(self.available('opus'), 'available')
        self.assertEqual(self.count.read_text().splitlines(), ['read'])

    def test_expired_cache_reads_again(self):
        self.assertEqual(self.available(), 'available')
        cache = self.path / 'cache/usage.json'
        value = json.loads(cache.read_text())
        value['read_at'] -= 61
        cache.write_text(json.dumps(value))
        self.raw.write_text(FIXTURE.replace('24%', '100%'))
        self.assertEqual(self.available(), 'unavailable')
        self.assertEqual(len(self.count.read_text().splitlines()), 2)

    def test_snapshot_contract(self):
        result = self.cli('snapshot')
        fields = dict(line.split('=', 1) for line in result.stdout.splitlines())
        self.assertEqual(fields['session_pct'], '12')
        self.assertEqual(fields['week_pct'], '24')
        self.assertEqual(fields['week_family'], 'Fable')
        reset = subprocess.check_output(['date', '-r', fields['week_reset'], '+%m-%d %H:%M'], text=True).strip()
        self.assertEqual(reset, '11-29 06:00')
        self.assertFalse((self.path / 'codex-calls').exists())
        self.assertFalse((self.path / 'cursor-calls').exists())

    def usage(self):
        result = self.cli('usage')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        self.assertNotIn('fixture-only-token', result.stdout)
        self.assertNotIn('private body', result.stdout)
        return json.loads(result.stdout)

    def test_usage_contract_and_server_cleanup(self):
        value = self.usage()
        self.assertEqual(set(value), {'claude', 'cursor', 'codex', 'deepseek', 'gemini'})
        self.assertEqual(value['claude']['session_pct'], 12)
        self.assertEqual(value['claude']['week_pct'], 24)
        self.assertEqual(value['claude']['week_family'], 'Fable')
        self.assertIsInstance(value['claude']['session_reset'], int)
        self.assertIsInstance(value['claude']['week_reset'], int)
        self.assertEqual(value['cursor'], {
            'cycle_start': 1793491200, 'cycle_end': 1796083200,
            'included_pct': 64.0, 'total_pct': 3.7, 'auto_pct': 3.9,
            'api_pct': 2.6, 'message': "You've used 64% of your included usage"})
        self.assertEqual(value['codex'], {'primary_pct': 12, 'primary_window_mins': 300,
                         'primary_reset': 1795798800, 'weekly_pct': 34,
                         'weekly_window_mins': 10080, 'weekly_reset': 1796256000})
        self.assertEqual(value['deepseek'], {
            'available': True, 'currency': 'USD', 'total': 9.78,
            'granted': 0.0, 'topped_up': 9.78, 'used_pct': 2.2, 'high': 10.0,
            'budget': 10.0})
        self.assertEqual(value['gemini'], {'accounts': [{'name': '', 'buckets': [{
            'group': 'Gemini Models', 'window': 'weekly', 'used_pct': 5.7, 'reset': 1797340337}],
            'credits': None}]})
        self.assertEqual((self.path / 'gemini-calls').read_text().splitlines(),
                         ['usage --json', '-p /credits --output-format json'])
        self.assertEqual(self.count.read_text().splitlines(), ['read'])
        self.assertEqual((self.path / 'codex-calls').read_text().splitlines(),
                         ['initialize', 'initialized', 'account/rateLimits/read'])
        self.assertEqual((self.path / 'deepseek-calls').read_text(), 'read')
        with self.assertRaises(ProcessLookupError):
            os.kill(int((self.path / 'codex-pid').read_text()), 0)

    def test_usage_failure_isolation(self):
        for flag, engine, error in [('READER_EXIT', 'claude', 'command failed (exit 1)'),
                                    ('CURSOR_FAIL', 'cursor', 'unreadable answer'),
                                    ('NO_LOGIN', 'cursor', 'no login'),
                                    ('HTTP_ERROR', 'cursor', 'http 401'),
                                    ('CODEX_FAIL', 'codex', 'unreadable answer'),
                                    ('DEEPSEEK_NO_KEY', 'deepseek', 'no key'),
                                    ('DEEPSEEK_HTTP_ERROR', 'deepseek', 'http 401'),
                                    ('DEEPSEEK_FAIL', 'deepseek', 'unreadable answer'),
                                    ('GEMINI_FAIL', 'gemini', 'unreadable answer')]:
            with self.subTest(flag=flag):
                self.env[flag] = '1'
                value = self.usage()
                del self.env[flag]
                if engine == 'gemini':
                    # Accounts fail one by one; the engine itself still answers.
                    self.assertEqual(value[engine], {'accounts': [{'name': '', 'error': error}]})
                    continue
                self.assertEqual(value[engine], {'error': error})
                for other in set(value) - {engine}:
                    self.assertNotIn('error', value[other])

    def test_gemini_credits_are_overflow(self):
        self.env['GEMINI_CREDITS_FIXTURE'] = str(ROOT / 'tests/fixtures/budget/gemini-credits.json')
        self.assertEqual(self.usage()['gemini']['accounts'][0]['credits'], {'total': 1250, 'high': 1250})
        # An unread balance keeps the weekly quota.
        self.env['GEMINI_CREDITS_FAIL'] = '1'
        value = self.usage()['gemini']['accounts'][0]
        self.assertEqual(value['credits'], {'error': 'unreadable answer'})
        self.assertEqual(value['buckets'][0]['used_pct'], 5.7)

    def test_gemini_accounts_read_one_by_one(self):
        signed_out = self.path / 'am-agy'
        signed_out.write_text('#!/bin/bash\necho "Error: Please sign in to view account usage."\nexit 1\n')
        signed_out.chmod(0o755)
        accounts = self.path / 'gemini-accounts'
        accounts.write_text(f'# comment\npersonal agy\nwork {signed_out}\nbad name here\n')
        self.env['GEMINI_ACCOUNTS_FILE'] = str(accounts)
        rows = self.usage()['gemini']['accounts']
        self.assertEqual([row['name'] for row in rows], ['personal', 'work'])
        self.assertEqual(rows[0]['buckets'][0]['used_pct'], 5.7)
        self.assertEqual(rows[1], {'name': 'work', 'error': 'signed out'})

    def usage_module(self):
        spec = importlib.util.spec_from_file_location('budget_usage', ROOT / 'modules/waker/budget-usage.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_codex_timeout_reaps_server(self):
        module = self.usage_module()
        self.env['CODEX_HANG'] = '1'
        with patch.dict(os.environ, self.env):
            self.assertEqual(module.bounded_read('codex', timeout=10), {'error': 'timed out'})
        pid = int((self.path / 'codex-pid').read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_claude_without_limits_says_so(self):
        # What `claude -p /usage` printed on 2026-12-28 with no login: exit 0, no windows.
        self.raw.write_text('Total cost:            $0.0000\nTotal duration (API):  0s\n')
        self.assertEqual(self.usage()['claude'], {'error': 'no limits reported'})

    def test_a_missing_claude_is_named(self):
        self.env['CLAUDE_BIN'] = str(self.path / 'no-such-claude')
        self.assertEqual(self.usage()['claude'], {'error': 'command not found'})

    def test_failure_reasons_never_quote_the_exception(self):
        module = self.usage_module()
        url_error = module.urllib.error.URLError
        for error, reason in [
                (subprocess.TimeoutExpired('private body', 12), 'timed out'),
                (TimeoutError('private body'), 'timed out'),
                (url_error(TimeoutError('private body')), 'timed out'),
                (url_error(OSError('private body')), 'no connection'),
                (FileNotFoundError('private body'), 'command not found'),
                (subprocess.CalledProcessError(127, 'private body'), 'command not found'),
                (subprocess.CalledProcessError(2, 'private body'), 'command failed (exit 2)'),
                (KeyError('private body'), 'unreadable answer'),
                (BlockingIOError('private body'), 'could not run'),
                (RuntimeError('private body'), 'unread')]:
            with self.subTest(error=repr(error)):
                self.assertEqual(module.failure(error), {'error': reason})

    def test_a_crashed_reader_is_named(self):
        module = self.usage_module()
        with patch.object(module.sys, 'executable', '/usr/bin/false'):
            self.assertEqual(module.bounded_read('claude'), {'error': 'reader crashed'})

    def test_cleanup_of_a_dead_group_keeps_the_reason(self):
        # macOS answers killpg with EPERM, not ESRCH, when the group holds only processes
        # that died and were not reaped yet. It must not hide why the read failed.
        module = self.usage_module()
        self.env['CODEX_HANG'] = '1'
        with patch.dict(os.environ, self.env), \
                patch.object(module.os, 'killpg', side_effect=PermissionError('private body')):
            self.assertEqual(module.bounded_read('codex', timeout=3), {'error': 'timed out'})

    def test_usage_has_its_own_limit(self):
        # 2026-12-28: on a loaded Mac the Claude read took 29.8s of the 30s it had.
        module = self.usage_module()
        self.assertGreaterEqual(module.USAGE_TIMEOUT, 60)
        self.env['CODEX_HANG'] = '1'
        with patch.dict(os.environ, self.env), patch.object(module, 'USAGE_TIMEOUT', 2):
            started = time.monotonic()
            self.assertEqual(module.isolated_read('codex'), {'error': 'timed out'})
        self.assertLess(time.monotonic() - started, 20)

    def test_agy_usage_gets_the_readers_limit_less_the_credits_request(self):
        # 2026-12-29: at load 100 both accounts passed their own 12s inside a 60s reader.
        slow = self.path / 'slow-agy'
        slow.write_text('#!/bin/bash\nexec sleep 9\n')
        slow.chmod(0o755)
        accounts = self.path / 'gemini-accounts'
        accounts.write_text(f'personal agy\nslow {slow}\n')
        self.env['GEMINI_ACCOUNTS_FILE'] = str(accounts)
        module = self.usage_module()
        with patch.dict(os.environ, self.env):
            # 24s for the reader leaves `agy usage` 6s: one slow account fails alone.
            rows = module.bounded_read('gemini', timeout=24)['accounts']
        self.assertEqual(rows[0]['buckets'][0]['used_pct'], 5.7)
        self.assertEqual(rows[1], {'name': 'slow', 'error': 'timed out'})

    def test_agy_requests_fit_inside_each_readers_limit(self):
        module = self.usage_module()
        for limit, usage in [(module.USAGE_TIMEOUT, 42), (module.TIMEOUT, 12)]:
            with self.subTest(limit=limit):
                waits = []

                def run(command, **options):
                    waits.append(options['timeout'])
                    return subprocess.CompletedProcess(command, 0, (
                        ROOT / 'tests/fixtures/budget/gemini.json').read_text(), '')

                with patch.dict(os.environ, self.env), patch.object(module.subprocess, 'run', run):
                    module.read_gemini(limit)
                self.assertEqual(waits, [usage, 12])
                self.assertLess(sum(waits), limit)

    def test_one_reader_that_cannot_start_keeps_the_others(self):
        module = self.usage_module()

        def read(engine, timeout):
            if engine == 'claude':
                raise BlockingIOError('private body')
            return {'ok': engine}

        out = io.StringIO()
        with patch.object(module, 'bounded_read', read), patch.object(module.sys, 'argv', ['budget-usage.py']), \
                contextlib.redirect_stdout(out):
            module.main()
        value = json.loads(out.getvalue())
        self.assertEqual(value['claude'], {'error': 'could not run'})
        self.assertEqual(value['codex'], {'ok': 'codex'})

    def test_optional_sentence_and_invalid_windows(self):
        module = self.usage_module()
        data = json.loads((ROOT / 'tests/fixtures/budget/cursor.json').read_text())
        data['displayMessage'] = 'No percentage in this sentence'
        self.assertNotIn('included_pct', module.cursor_windows(data))
        data['displayMessage'] = 'You have used 12.5% of your included usage'
        self.assertEqual(module.cursor_windows(data)['included_pct'], 12.5)
        data['planUsage']['totalPercentUsed'] = None
        with self.assertRaises(ValueError):
            module.cursor_windows(data)
        with self.assertRaises((KeyError, TypeError)):
            module.codex_windows({'rateLimits': {'primary': None}})
        gemini = json.loads((ROOT / 'tests/fixtures/budget/gemini.json').read_text())
        bucket = gemini['command']['data']['groups'][0]['buckets'][0]
        bucket['remaining_fraction'] = 0.0
        self.assertEqual(module.gemini_windows(gemini)['buckets'][0]['used_pct'], 100.0)
        bucket['remaining_fraction'] = None
        with self.assertRaises(ValueError):
            module.gemini_windows(gemini)
        with self.assertRaises(ValueError):
            module.gemini_windows({**gemini, 'status': 'ERROR'})
        gemini['command']['data']['groups'] = []
        with self.assertRaises(ValueError):
            module.gemini_windows(gemini)
        pro = json.loads((ROOT / 'tests/fixtures/budget/gemini-pro.json').read_text())
        rows = module.gemini_windows(pro)['buckets']
        self.assertEqual([(b['group'], b['window']) for b in rows], [
            ('Gemini Models', 'weekly'), ('Gemini Models', '5h'),
            ('Claude and GPT models', 'weekly'), ('Claude and GPT models', '5h')])
        # A bucket never used yet comes with an empty reset time.
        self.assertIsInstance(rows[0]['reset'], int)
        self.assertIsNone(rows[2]['reset'])
        credits = json.loads((ROOT / 'tests/fixtures/budget/gemini-credits.json').read_text())
        credits['command']['data']['remaining_credits'] = 0
        credits['response'] = 'Remaining credits\t0\n'
        self.assertEqual(module.gemini_credits(credits, directory=self.path / 'zero'),
                         {'total': 0, 'high': 0})
        none = json.loads((ROOT / 'tests/fixtures/budget/gemini-no-credits.json').read_text())
        self.assertIsNone(module.gemini_credits(none, directory=self.path / 'gc'))
        self.assertEqual(module.gemini_accounts(self.path / 'missing'), [('', 'agy')])
        with self.assertRaises(ValueError):
            module.gemini_credits({**none, 'error': 'signed out'}, directory=self.path / 'gc')
        with self.assertRaises(ValueError):
            module.gemini_credits({'status': 'SUCCESS', 'response': 'Weekly\t94%\n'},
                                  directory=self.path / 'gc')
        first = module.gemini_credits({'status': 'SUCCESS', 'response': 'AI Credits: 800\n'},
                                      directory=self.path / 'gc')
        self.assertEqual(first, {'total': 800, 'high': 800})
        later = module.gemini_credits({'status': 'SUCCESS', 'response': 'AI Credits: 200\n'},
                                      directory=self.path / 'gc')
        self.assertEqual(later, {'total': 200, 'high': 800})
        deepseek = json.loads((ROOT / 'tests/fixtures/budget/deepseek.json').read_text())
        self.assertEqual(module.deepseek_balance(deepseek)['currency'], 'USD')
        with self.assertRaises(ValueError):
            module.deepseek_balance({'is_available': True, 'balance_infos': []})
        store = self.path / 'deepseek-meter'
        base = module.deepseek_balance(deepseek)
        fixed = module.deepseek_credit_meter(base, directory=store, budget=10)
        self.assertEqual(fixed['budget'], 10.0)
        self.assertEqual(fixed['high'], 10.0)
        self.assertEqual(fixed['used_pct'], 2.2)
        half = module.deepseek_credit_meter({**base, 'total': 5.0}, directory=store, budget=10)
        self.assertEqual(half['used_pct'], 50.0)
        over = module.deepseek_credit_meter({**base, 'total': 20.0}, directory=store, budget=10)
        self.assertEqual(over['high'], 20.0)
        self.assertEqual(over['used_pct'], 0.0)
        with patch.object(module, 'deepseek_credit_budget', return_value=None):
            first = module.deepseek_credit_meter(base, directory=store / 'water')
            self.assertEqual(first['used_pct'], 0.0)
            self.assertEqual(first['high'], 9.78)
            self.assertNotIn('budget', first)
            second = module.deepseek_credit_meter({**base, 'total': 4.89}, directory=store / 'water')
            self.assertEqual(second['high'], 9.78)
            self.assertEqual(second['used_pct'], 50.0)

    def test_usage_help(self):
        result = self.cli()
        self.assertEqual(result.returncode, 2)
        self.assertIn('usage |', result.stderr)

    def test_missing_arguments(self):
        # An engine alone is enough; the model is optional (Codex ignores it).
        self.assertEqual(self.cli('available').returncode, 2)
        self.assertEqual(self.cli('available', '--engine').returncode, 2)
        self.assertEqual(self.cli('available', '--engine', 'claude').returncode, 0)


if __name__ == '__main__':
    unittest.main()
