/**
 * Cordis plugin: map DeepSeek Harness session lifecycle to registry-hook dsh.
 *
 * Session identity is `session.id` (from `session.header.id` on `@deepseek-ai/dsh-session`).
 * Events: session/created → ensure, user/message → ping, turn/end → heartbeat,
 * session/disposed → end; title/model updates (session/title, model/selection,
 * request/header, request/context, agent/created) → ensure when changed.
 * Fail open: never throw from a listener (a throw on session/created would veto creation).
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
 * Normalize a string field, returning undefined when absent or blank.
 * @param {unknown} value
 * @returns {string | undefined}
 */
function nonEmptyString(value) {
  if (typeof value !== 'string') return undefined
  const trimmed = value.trim()
  return trimmed ? trimmed : undefined
}

/**
 * Read the current session title from tracked event state, optional Cordis
 * title/projection services, or direct properties on the session.
 * @param {object} session
 * @param {{ title?: string }} [tracked]
 * @param {object} [ctx]
 * @returns {string | undefined}
 */
function readTitle(session, tracked, ctx) {
  const direct = nonEmptyString(tracked?.title)
  if (direct) return direct
  try {
    const fromService = nonEmptyString(ctx?.sessionTitle?.get?.(session)?.title)
    if (fromService) return fromService
  } catch {
    // optional service may be absent or unready
  }
  try {
    const snap = ctx?.sessionProjections?.snapshot?.(session, ['title'])
    const fromProj = nonEmptyString(snap?.values?.title)
    if (fromProj) return fromProj
  } catch {
    // optional service may be absent or unready
  }
  return nonEmptyString(session?.title) ?? nonEmptyString(session?.header?.title)
}

/**
 * Read the active model id from tracked event state, Session's folded
 * requestHeader/requestContext, optional Cordis projections/agents, or direct fields.
 * @param {object} session
 * @param {{ model?: string }} [tracked]
 * @param {object} [ctx]
 * @returns {string | undefined}
 */
function readModel(session, tracked, ctx) {
  const direct = nonEmptyString(tracked?.model)
  if (direct) return direct
  try {
    const fromHeader = nonEmptyString(session?.requestHeader?.()?.config?.model)
    if (fromHeader) return fromHeader
  } catch {
    // ignore
  }
  try {
    const fromCtx = nonEmptyString(session?.requestContext?.()?.model)
    if (fromCtx) return fromCtx
  } catch {
    // ignore
  }
  try {
    const sel = ctx?.sessionProjections?.snapshot?.(session, ['modelSelection'])?.values?.modelSelection
    const fromProj = nonEmptyString(sel?.next?.model) ?? nonEmptyString(sel?.lastUsed?.model)
    if (fromProj) return fromProj
  } catch {
    // ignore
  }
  try {
    const id = session?.id ?? session?.header?.id
    const fromAgent = id ? nonEmptyString(ctx?.agents?.get?.(id)?.model?.current?.()?.model) : undefined
    if (fromAgent) return fromAgent
  } catch {
    // ignore
  }
  return nonEmptyString(session?.model) ?? nonEmptyString(session?.header?.model)
}

const META_EVENT_EXTRACTORS = {
  'session/title': (event) => {
    const title = nonEmptyString(event?.data?.title)
    return title ? { key: 'title', value: title } : undefined
  },
  'model/selection': (event) => {
    const model = nonEmptyString(event?.data?.model)
    return model ? { key: 'model', value: model } : undefined
  },
  'request/header': (event) => {
    const model = nonEmptyString(event?.data?.header?.config?.model)
    return model ? { key: 'model', value: model } : undefined
  },
  'request/context': (event) => {
    const model = nonEmptyString(event?.data?.model)
    return model ? { key: 'model', value: model } : undefined
  },
}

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
 * @param {{ title?: string, model?: string }} [meta]
 * @returns {Record<string, string>}
 */
export function payloadFor(session, meta) {
  const header = session?.header || {}
  const id = session?.id ?? header.id ?? ''
  const out = {
    session_id: String(id),
    cwd: typeof header.cwd === 'string' && header.cwd ? header.cwd : process.cwd(),
  }
  if (header.parentSession) {
    out.parent_session_id = String(header.parentSession)
  }
  const title = readTitle(session, meta)
  if (title) {
    out.title = title
  }
  const model = readModel(session, meta)
  if (model) {
    out.model = model
  }
  return out
}

/**
 * Spawn registry-hook dsh <event> with JSON stdin. Detached, fail-open.
 * @param {string} event ensure|ping|heartbeat|end
 * @param {object} session
 * @param {{ spawnFn?: typeof spawn, hookPath?: string, meta?: { title?: string, model?: string } }} [opts]
 */
export function runLifecycle(event, session, opts = {}) {
  try {
    const hook = opts.hookPath || resolveHook()
    const body = JSON.stringify(payloadFor(session, opts.meta))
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
  const sessionMeta = new WeakMap()

  function syncMeta(session, patch = {}) {
    const prev = (session && typeof session === 'object' ? sessionMeta.get(session) : undefined) || {}
    const next = {
      title: patch.title ?? readTitle(session, prev, ctx),
      model: patch.model ?? readModel(session, prev, ctx),
    }
    if (session && typeof session === 'object') {
      sessionMeta.set(session, next)
    }
    return { prev, next }
  }

  ctx.on('session/created', (session) => {
    const { next } = syncMeta(session)
    run('ensure', session, { meta: next })
  })
  ctx.on('agent/created', (payload) => {
    const agent = payload?.agent
    const session = agent?.session
    if (!session) return
    const agentModel = nonEmptyString(agent?.model?.current?.()?.model)
    const { prev, next } = syncMeta(session, agentModel ? { model: agentModel } : {})
    if (next.model && next.model !== prev.model) {
      run('ensure', session, { meta: next })
    }
  })
  ctx.on('session/disposed', (session) => {
    const { next } = syncMeta(session)
    if (session && typeof session === 'object') {
      sessionMeta.delete(session)
    }
    run('end', session, { meta: next })
  })
  ctx.on('session/event', (session, event) => {
    const type = event && event.type
    if (type === 'user/message') {
      const { next } = syncMeta(session)
      run('ping', session, { meta: next })
      return
    }
    if (type === 'turn/end') {
      const { next } = syncMeta(session)
      run('heartbeat', session, { meta: next })
      return
    }
    const extractor = type ? META_EVENT_EXTRACTORS[type] : undefined
    if (!extractor) return
    const found = extractor(event)
    if (!found) return
    const { prev, next } = syncMeta(session, { [found.key]: found.value })
    if (next[found.key] !== prev[found.key]) {
      run('ensure', session, { meta: next })
    }
  })
}
