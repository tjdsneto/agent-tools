/**
 * Cordis plugin: run secret-guard before every DeepSeek Harness shell call.
 *
 * DeepSeek Harness has no hooks.json. `tools/pre-execute` sees each tool call before it
 * runs; for a bash/pwsh/shell call this hands the command to `../bin/secret-guard claude`
 * in Claude Code's PreToolUse payload shape, so every harness runs the same check, and
 * turns its deny into a Cordis `{ kind: 'deny' }`.
 * Fail open: a missing guard, a timeout, or a bad reply never blocks a call.
 *
 * @module secret-guard-dsh
 */

import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'secret-guard'

const HERE = dirname(fileURLToPath(import.meta.url))
const TIMEOUT_MS = 10_000
const FALLBACK_REASON = "Blocked: this command would print a secret file's contents to stdout."

/**
 * Resolve the guard: SECRET_GUARD_BIN, else the module's own bin/secret-guard.
 * @returns {string}
 */
export function resolveGuard() {
  return process.env.SECRET_GUARD_BIN || join(HERE, '..', 'bin', 'secret-guard')
}

/**
 * Run a command and collect stdout. Resolves '' on any failure or timeout.
 * @param {string} command
 * @param {string[]} args
 * @param {string} stdin
 * @param {number} timeoutMs
 * @returns {Promise<string>}
 */
function run(command, args, stdin, timeoutMs) {
  return new Promise((resolve) => {
    let output = ''
    let settled = false
    let timer
    const done = (value) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      resolve(value)
    }
    let child
    try {
      child = spawn(command, args, { stdio: ['pipe', 'pipe', 'ignore'] })
    } catch {
      resolve('')
      return
    }
    timer = setTimeout(() => {
      try { child.kill('SIGKILL') } catch {}
      done('')
    }, timeoutMs)
    child.stdout?.on('data', (chunk) => { output += String(chunk) })
    child.on('error', () => done(''))
    child.on('close', () => done(output))
    try { child.stdin?.end(stdin) } catch { done('') }
  })
}

/**
 * The shell command of a bash/pwsh/shell tool call, else undefined.
 * @param {any} exec
 * @returns {string | undefined}
 */
export function commandOf(exec) {
  if (!exec || (exec.name !== 'bash' && exec.name !== 'pwsh' && exec.name !== 'shell')) return undefined
  const args = exec.arguments
  if (!args || typeof args !== 'object') return undefined
  const command = args.command ?? args.CommandLine
  return typeof command === 'string' && command ? command : undefined
}

/**
 * Ask the guard about one command. Resolves a deny reason, or undefined to allow.
 * @param {string} command
 * @param {{ guard?: string, timeoutMs?: number }} [opts]
 * @returns {Promise<string | undefined>}
 */
export async function denyReason(command, opts = {}) {
  const guard = opts.guard || resolveGuard()
  if (!existsSync(guard)) return undefined
  const stdout = await run(
    guard,
    ['claude'],
    JSON.stringify({ tool_name: 'Bash', tool_input: { command } }),
    opts.timeoutMs ?? TIMEOUT_MS,
  )
  if (!stdout.trim()) return undefined
  const output = JSON.parse(stdout)?.hookSpecificOutput
  if (output?.permissionDecision !== 'deny') return undefined
  return output.permissionDecisionReason || FALLBACK_REASON
}

/**
 * @param {import('@deepseek-ai/cordis').Context} ctx
 */
export function apply(ctx) {
  ctx.on('tools/pre-execute', async (exec, next) => {
    try {
      const command = commandOf(exec)
      if (command !== undefined) {
        const reason = await denyReason(command)
        if (reason) return { kind: 'deny', reason }
      }
    } catch {
      // fail open
    }
    return next()
  })
}
