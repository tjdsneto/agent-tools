#!/usr/bin/env node
/**
 * Fixture test for dsh/index.js: every case in cases.tsv goes through the Cordis
 * `tools/pre-execute` handler as a DeepSeek Harness bash call. Does not load Cordis
 * or a live dsh; the handler spawns the real bin/secret-guard.
 */
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const { apply, commandOf, resolveGuard } = await import(join(here, '..', 'dsh', 'index.js'))

assert.equal(resolveGuard(), join(here, '..', 'bin', 'secret-guard'))

const handlers = {}
apply({ on: (event, fn) => { handlers[event] = fn } })
const preExecute = handlers['tools/pre-execute']
assert.equal(typeof preExecute, 'function', 'apply() registers tools/pre-execute')

const PASSED = Symbol('next')
const next = () => PASSED

const cases = readFileSync(join(here, 'cases.tsv'), 'utf8')
  .split('\n')
  .filter((line) => line && !line.startsWith('#'))
  .map((line) => {
    const tab = line.indexOf('\t')
    return { expect: line.slice(0, tab), command: line.slice(tab + 1) }
  })
assert.ok(cases.length >= 7, 'cases.tsv has the fixtures')

let failures = 0
for (const { expect, command } of cases) {
  const result = await preExecute({ name: 'bash', arguments: { command } }, next)
  const got = result === PASSED ? 'allow' : result?.kind
  if (got !== expect) {
    failures++
    console.error(`FAIL dsh ${expect}: ${command} (got ${got})`)
  } else if (expect === 'deny') {
    assert.match(result.reason, /secret file's contents/)
  }
}
assert.equal(failures, 0, `${failures} dsh case(s) failed`)

// pwsh and an Antigravity-style CommandLine argument go through the same check.
assert.equal((await preExecute({ name: 'pwsh', arguments: { CommandLine: 'cat .env' } }, next))?.kind, 'deny')
// A tool that is not a shell is never checked.
assert.equal(commandOf({ name: 'read_file', arguments: { path: '.env' } }), undefined)
assert.equal(await preExecute({ name: 'read_file', arguments: { command: 'cat .env' } }, next), PASSED)
// Fail open: a missing guard allows the call.
process.env.SECRET_GUARD_BIN = join(here, 'no-such-guard')
assert.equal(await preExecute({ name: 'bash', arguments: { command: 'cat .env' } }, next), PASSED)
delete process.env.SECRET_GUARD_BIN

console.log(`OK test_dsh_plugin (${cases.length} cases)`)
