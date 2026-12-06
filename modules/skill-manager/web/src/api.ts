import type { AppData } from './types'

export async function loadAppData(): Promise<AppData> {
  const res = await fetch('/api/data', { cache: 'no-store' })
  if (!res.ok) {
    throw new Error(`Falha ao carregar inventário (${res.status}). Rode regenerate.sh e suba serve.py.`)
  }
  return res.json() as Promise<AppData>
}
