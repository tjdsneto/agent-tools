/**
 * Cordis plugin: map DeepSeek Harness session lifecycle to registry-hook dsh.
 *
 * Session identity is `session.id` (from `session.header.id` on `@deepseek-ai/dsh-session`).
 * Events: session/created → ensure, user/message → ping, turn/end → heartbeat,
 * session/disposed → end; title/model updates (session/title, model/selection,
 * request/header, request/context, agent/created) → ensure when changed.
 * Title and model are read from the session itself (its logged `session/title` events,
 * requestHeader()/requestContext()), never from other Cordis services: the plugin injects
 * only `sessions`, and Cordis throws on reads of services it does not inject.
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
 * Fold the latest logged `session/title` from the session's own event log.
 * This is what dsh's SessionTitleService.get does (`foldSessionTitle(session.snapshotEvents())`),
 * done here because the plugin cannot read that service: it injects only `sessions`, and
 * Cordis throws on any other `ctx.<service>` read. A resumed session's log is seeded before
 * `session/created`, so its stored title is found here even though no `session/title`
 * `session/event` fires for it.
 * @param {object} session
 * @returns {string | undefined}
 */
function foldLoggedTitle(session) {
  try {
    const events = session?.snapshotEvents?.()
    if (!Array.isArray(events)) return undefined
    for (let i = events.length - 1; i >= 0; i--) {
      if (events[i]?.type === 'session/title') return nonEmptyString(events[i]?.data?.title)
    }
  } catch {
    // fail open
  }
  return undefined
}

/**
 * Read the current session title from tracked event state, the session's logged
 * `session/title` events, or direct properties on the session.
 * @param {object} session
 * @param {{ title?: string }} [tracked]
 * @returns {string | undefined}
 */
function readTitle(session, tracked) {
  return nonEmptyString(tracked?.title)
    ?? foldLoggedTitle(session)
    ?? nonEmptyString(session?.title)
    ?? nonEmptyString(session?.header?.title)
}

/**
 * Read the active model id from tracked event state, the Session's folded
 * requestHeader()/requestContext(), or direct fields.
 * @param {object} session
 * @param {{ model?: string }} [tracked]
 * @returns {string | undefined}
 */
function readModel(session, tracked) {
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
      title: patch.title ?? readTitle(session, prev),
      model: patch.model ?? readModel(session, prev),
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
