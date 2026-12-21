import type { AppData, LifecycleKind, LifecycleLabel, Skill } from './types'

const KINDS: LifecycleKind[] = ['scaffold', 'knowledge', 'taste', 'unknown']

export const kindOf = (s: Skill): LifecycleKind => s.lifecycle?.kind || 'unknown'

/** Labels come from build.py (lifecycle.py LABELS); an older payload without them shows the bare ids. */
export const lifecycleLabels = (data: AppData): LifecycleLabel[] =>
  data.lifecycle_kinds?.length
    ? data.lifecycle_kinds
    : KINDS.map((id) => ({ id, title: id, expires: '', description: '' }))

export const lifecycleLabel = (data: AppData, kind: LifecycleKind): LifecycleLabel =>
  lifecycleLabels(data).find((k) => k.id === kind) || { id: kind, title: kind, expires: '', description: '' }
