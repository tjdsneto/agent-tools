/**
 * Cordis plugin: map DeepSeek Harness session lifecycle to registry-hook dsh.
 *
 * Session identity is `session.id` (from `session.header.id` on `@deepseek-ai/dsh-session`).
 * Events: session/created → ensure, user/message → ping, turn/end → heartbeat,
 * session/disposed → end. Fail open: never throw from a listener (a throw on
 * session/created would veto creation).
 *
 * @module agent-registry-dsh
 */

import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'agent-registry'
export const inject = ['sessions']

const HERE = dirname(fileURLToPath(import.meta.url))

/**
 * Resolve the registry-hook binary.
 * @returns {string}
 */
export function resolveHook() {
  if (process.env.AGENT_REGISTRY_HOOK) return process.env.AGENT_REGISTRY_HOOK
  const sibling = join(HERE, '..', 'scripts', 'registry-hook')
  if (existsSync(sibling)) return sibling
  return 'registry-hook'
}

/**
 * Build the JSON stdin payload registry-hook expects.
 * @param {object} session
 * @returns {Record<string, string>}
 */
export function payloadFor(session) {
  const header = session?.header || {}
  const id = session?.id ?? header.id ?? ''
  const out = {
    session_id: String(id),
    cwd: typeof header.cwd === 'string' && header.cwd ? header.cwd : process.cwd(),
  }
  if (header.parentSession) {
    out.parent_session_id = String(header.parentSession)
  }
  return out
}

/**
 * Spawn registry-hook dsh <event> with JSON stdin. Detached, fail-open.
 * @param {string} event ensure|ping|heartbeat|end
 * @param {object} session
 * @param {{ spawnFn?: typeof spawn, hookPath?: string }} [opts]
 */
export function runLifecycle(event, session, opts = {}) {
  try {
    const hook = opts.hookPath || resolveHook()
    const body = JSON.stringify(payloadFor(session))
    const spawnFn = opts.spawnFn || spawn
    const child = spawnFn(hook, ['dsh', event], {
      stdio: ['pipe', 'ignore', 'ignore'],
      detached: true,
      env: {
        ...process.env,
        AGENT_REGISTRY_PROVIDER: process.env.AGENT_REGISTRY_PROVIDER || 'deepseek',
      },
    })
    if (typeof child.unref === 'function') child.unref()
    if (child.stdin && typeof child.stdin.end === 'function') {
      child.stdin.end(body)
    }
  } catch {
    // fail open
  }
}

/**
 * @param {import('@deepseek-ai/cordis').Context} ctx
 * @param {{ run?: typeof runLifecycle }} [deps] test seam
 */
export function apply(ctx, deps = {}) {
  const run = deps.run || runLifecycle
  ctx.on('session/created', (session) => {
    run('ensure', session)
  })
  ctx.on('session/disposed', (session) => {
    run('end', session)
  })
  ctx.on('session/event', (session, event) => {
    const type = event && event.type
    if (type === 'user/message') run('ping', session)
    else if (type === 'turn/end') run('heartbeat', session)
  })
}
