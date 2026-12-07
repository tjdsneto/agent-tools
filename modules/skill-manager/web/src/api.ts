import type { AppData } from './types'

export async function loadAppData(): Promise<AppData> {
  const res = await fetch('/api/data', { cache: 'no-store' })
  if (!res.ok) {
    throw new Error(`Falha ao carregar inventário (${res.status}). Rode regenerate.sh e suba serve.py.`)
  }
  return res.json() as Promise<AppData>
}

export async function refreshInventory(): Promise<{ ok: boolean; created_at?: string; error?: string }> {
  const res = await fetch('/api/refresh', { method: 'POST', cache: 'no-store' })
  const body = (await res.json().catch(() => ({}))) as {
    ok?: boolean
    created_at?: string
    error?: string
    stderr?: string
  }
  if (!res.ok || !body.ok) {
    return {
      ok: false,
      error: body.error || body.stderr || `refresh falhou (${res.status})`,
      created_at: body.created_at,
    }
  }
  return { ok: true, created_at: body.created_at }
}

export async function loadMeta(): Promise<{ agent_tools_skills?: string }> {
  const res = await fetch('/api/meta', { cache: 'no-store' })
  if (!res.ok) return {}
  return (await res.json()) as { agent_tools_skills?: string }
}

export type SkillTreeFile = { path: string; size: number; textish: boolean }

export async function loadSkillTree(
  dir: string,
): Promise<{ ok: boolean; files?: SkillTreeFile[]; error?: string; root?: string }> {
  const res = await fetch(`/api/skill-tree?dir=${encodeURIComponent(dir)}`, { cache: 'no-store' })
  return (await res.json()) as { ok: boolean; files?: SkillTreeFile[]; error?: string; root?: string }
}

export async function loadSkillFile(
  dir: string,
  path: string,
): Promise<{ ok: boolean; content?: string; error?: string }> {
  const res = await fetch(
    `/api/skill-file?dir=${encodeURIComponent(dir)}&path=${encodeURIComponent(path)}`,
    { cache: 'no-store' },
  )
  return (await res.json()) as { ok: boolean; content?: string; error?: string }
}

export async function loadSkillDiff(
  left: string,
  right: string,
  path = 'SKILL.md',
): Promise<{ ok: boolean; diff?: string; identical?: boolean; error?: string }> {
  const res = await fetch(
    `/api/skill-diff?left=${encodeURIComponent(left)}&right=${encodeURIComponent(right)}&path=${encodeURIComponent(path)}`,
    { cache: 'no-store' },
  )
  return (await res.json()) as { ok: boolean; diff?: string; identical?: boolean; error?: string }
}
