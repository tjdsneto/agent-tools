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
