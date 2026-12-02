#!/usr/bin/env node
/**
 * Fixture test for plugin/dsh: apply() maps Cordis events to registry-hook spawns.
 * Does not load Cordis or call a live dsh binary.
 */
import assert from 'node:assert/strict'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const pluginPath = join(here, '..', 'plugin', 'dsh', 'index.js')
const {
  apply,
  payloadFor,
  resolveHook,
  runLifecycle,
} = await import(pluginPath)

const session = {
  id: 'sess-fixture-1',
  header: {
    id: 'sess-fixture-1',
    cwd: '/tmp/dsh-fixture',
    parentSession: 'parent-9',
  },
}

assert.equal(payloadFor(session).session_id, 'sess-fixture-1')
assert.equal(payloadFor(session).cwd, '/tmp/dsh-fixture')
assert.equal(payloadFor(session).parent_session_id, 'parent-9')

const sibling = resolveHook()
assert.ok(sibling.includes('registry-hook'), `unexpected hook path: ${sibling}`)

const calls = []
function fakeSpawn(cmd, args, opts) {
  calls.push({ cmd, args, opts, stdin: null })
  return {
    stdin: {
      end(body) {
        calls[calls.length - 1].stdin = body
      },
    },
    unref() {},
  }
}

runLifecycle('ensure', session, { spawnFn: fakeSpawn, hookPath: '/bin/registry-hook' })
assert.equal(calls.length, 1)
assert.deepEqual(calls[0].args, ['dsh', 'ensure'])
assert.equal(JSON.parse(calls[0].stdin).session_id, 'sess-fixture-1')
assert.equal(calls[0].opts.env.AGENT_REGISTRY_PROVIDER, 'deepseek')

const routed = []
const handlers = {}
apply(
  {
    on(event, fn) {
      handlers[event] = fn
    },
  },
  {
    run(event, sess) {
      routed.push([event, sess.id])
    },
  },
)

assert.equal(typeof handlers['session/created'], 'function')
assert.equal(typeof handlers['session/disposed'], 'function')
assert.equal(typeof handlers['session/event'], 'function')

handlers['session/created'](session)
handlers['session/event'](session, { type: 'user/message' })
handlers['session/event'](session, { type: 'turn/end' })
handlers['session/event'](session, { type: 'assistant/message' })
handlers['session/disposed'](session)

assert.deepEqual(routed, [
  ['ensure', 'sess-fixture-1'],
  ['ping', 'sess-fixture-1'],
  ['heartbeat', 'sess-fixture-1'],
  ['end', 'sess-fixture-1'],
])

console.log('ok — dsh Cordis plugin fixture')
