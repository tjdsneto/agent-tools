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
assert.equal('title' in payloadFor(session), false)
assert.equal('model' in payloadFor(session), false)

// Blank / whitespace-only values stay absent (no invented values).
assert.deepEqual(
  Object.keys(payloadFor(session, { title: '   ', model: '' })).sort(),
  ['cwd', 'parent_session_id', 'session_id'],
)

// requestHeader() / requestContext() and meta overrides populate model and title.
const sessionWithHeader = {
  id: 'sess-fixture-2',
  header: { id: 'sess-fixture-2', cwd: '/tmp/dsh-fixture' },
  requestHeader: () => ({ config: { provider: 'deepseek-official', model: 'deepseek-flash' } }),
  requestContext: () => ({ provider: 'deepseek-official', model: 'deepseek-fallback' }),
}
assert.equal(payloadFor(sessionWithHeader).model, 'deepseek-flash')
assert.equal('title' in payloadFor(sessionWithHeader), false)

const sessionWithContextOnly = {
  id: 'sess-fixture-3',
  header: { id: 'sess-fixture-3', cwd: '/tmp/dsh-fixture' },
  requestHeader: () => undefined,
  requestContext: () => ({ provider: 'deepseek-official', model: 'deepseek-v4-pro' }),
}
assert.equal(payloadFor(sessionWithContextOnly).model, 'deepseek-v4-pro')
assert.deepEqual(
  payloadFor(session, { title: '  Fix dsh board  ', model: 'deepseek-v4-pro' }),
  {
    session_id: 'sess-fixture-1',
    cwd: '/tmp/dsh-fixture',
    parent_session_id: 'parent-9',
    title: 'Fix dsh board',
    model: 'deepseek-v4-pro',
  },
)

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

runLifecycle('ensure', session, {
  spawnFn: fakeSpawn,
  hookPath: '/bin/registry-hook',
  meta: { title: 'First prompt', model: 'deepseek-flash' },
})
assert.equal(calls.length, 1)
assert.deepEqual(calls[0].args, ['dsh', 'ensure'])
assert.deepEqual(JSON.parse(calls[0].stdin), {
  session_id: 'sess-fixture-1',
  cwd: '/tmp/dsh-fixture',
  parent_session_id: 'parent-9',
  title: 'First prompt',
  model: 'deepseek-flash',
})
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
    run(event, sess, opts) {
      routed.push([event, sess.id, payloadFor(sess, opts?.meta)])
    },
  },
)

assert.equal(typeof handlers['session/created'], 'function')
assert.equal(typeof handlers['agent/created'], 'function')
assert.equal(typeof handlers['session/disposed'], 'function')
assert.equal(typeof handlers['session/event'], 'function')

handlers['session/created'](session)
handlers['agent/created']({
  agent: {
    session,
    model: { current: () => ({ provider: 'deepseek-official', model: 'deepseek-flash' }) },
  },
})
// Duplicate agent/created with same model does not emit a second ensure.
handlers['agent/created']({
  agent: {
    session,
    model: { current: () => ({ provider: 'deepseek-official', model: 'deepseek-flash' }) },
  },
})
handlers['session/event'](session, { type: 'user/message' })
// Same model via request/header and request/context does not re-emit ensure.
handlers['session/event'](session, {
  type: 'request/header',
  data: { header: { config: { provider: 'deepseek-official', model: 'deepseek-flash' } }, reason: 'initial' },
})
handlers['session/event'](session, {
  type: 'request/context',
  data: { provider: 'deepseek-official', model: 'deepseek-flash' },
})
// Fallback title then LLM title then model switch all emit ensure with updated metadata.
handlers['session/event'](session, {
  type: 'session/title',
  data: { title: 'fallback title' },
})
handlers['session/event'](session, {
  type: 'session/title',
  data: { title: 'fallback title' },
})
handlers['session/event'](session, {
  type: 'session/title',
  data: { title: '   ' },
})
handlers['session/event'](session, {
  type: 'session/title',
  data: { title: 'Show dsh title and model' },
})
handlers['session/event'](session, {
  type: 'model/selection',
  data: { provider: 'deepseek-official', model: 'deepseek-v4-pro' },
})
handlers['session/event'](session, { type: 'turn/end' })
handlers['session/event'](session, { type: 'assistant/message' })
handlers['session/disposed'](session)

assert.deepEqual(
  routed.map(([ev, id]) => [ev, id]),
  [
    ['ensure', 'sess-fixture-1'],
    ['ensure', 'sess-fixture-1'],
    ['ping', 'sess-fixture-1'],
    ['ensure', 'sess-fixture-1'],
    ['ensure', 'sess-fixture-1'],
    ['ensure', 'sess-fixture-1'],
    ['heartbeat', 'sess-fixture-1'],
    ['end', 'sess-fixture-1'],
  ],
)
assert.equal('model' in routed[0][2], false)
assert.equal('title' in routed[0][2], false)
assert.equal(routed[1][2].model, 'deepseek-flash')
assert.equal(routed[3][2].title, 'fallback title')
assert.equal(routed[4][2].title, 'Show dsh title and model')
assert.equal(routed[5][2].model, 'deepseek-v4-pro')
assert.equal(routed[6][2].title, 'Show dsh title and model')
assert.equal(routed[6][2].model, 'deepseek-v4-pro')

// Resumed session picks up title/model from ctx.sessionTitle and session.requestHeader() on session/created.
const resumedCalls = []
const resumedHandlers = {}
const resumedSession = {
  id: 'sess-resumed-1',
  header: { id: 'sess-resumed-1', cwd: '/tmp/dsh-resumed' },
  requestHeader: () => ({ config: { provider: 'deepseek-official', model: 'deepseek-flash' } }),
}
apply(
  {
    sessionTitle: { get: (s) => (s === resumedSession ? { title: 'Resumed chat' } : undefined) },
    on(event, fn) {
      resumedHandlers[event] = fn
    },
  },
  {
    run(event, sess, opts) {
      resumedCalls.push([event, payloadFor(sess, opts?.meta)])
    },
  },
)
resumedHandlers['session/created'](resumedSession)
assert.deepEqual(resumedCalls, [
  [
    'ensure',
    {
      session_id: 'sess-resumed-1',
      cwd: '/tmp/dsh-resumed',
      title: 'Resumed chat',
      model: 'deepseek-flash',
    },
  ],
])

console.log('ok — dsh Cordis plugin fixture')
