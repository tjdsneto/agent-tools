import type { DecisionMeta, Scope, ValueState } from './types'

export const VALUE_LABELS: Record<ValueState | 'pending', string> = {
  pending: 'Sem decisão',
  enable: 'Habilitar',
  disable: 'Desabilitar',
  uninstall: 'Desinstalar',
  review: 'Revisar',
}

export const VALUE_STATES: ValueState[] = ['enable', 'disable', 'uninstall', 'review']

export const SCOPE_LABELS: Record<Scope, string> = {
  global: 'Global',
  project: 'Por projeto',
  'on-demand': 'Sob demanda',
}

export const INVOCATION_LABELS: Record<string, string> = {
  'usuário-e-modelo': 'Usuário e modelo',
  'só-usuário': 'Só usuário (slash/menu)',
  'só-modelo': 'Só modelo',
  'plugin-desabilitado': 'Plugin instalado, não habilitado',
}

const VALUE_KEY = 'skill-manager-value-v2'
const VALUE_KEY_LEGACY = 'skill-manager-value-v1'
const META_KEY = 'skill-manager-meta-v2'

const LEGACY_MAP: Record<string, ValueState> = {
  keep: 'enable',
  remove: 'uninstall',
  reflect: 'review',
  enable: 'enable',
  disable: 'disable',
  uninstall: 'uninstall',
  review: 'review',
}

export function loadDecisions(): Record<string, { state: ValueState }> {
  try {
    const rawV2 = localStorage.getItem(VALUE_KEY)
    const raw = JSON.parse(rawV2 || localStorage.getItem(VALUE_KEY_LEGACY) || '{}') as Record<
      string,
      { state?: string }
    >
    const out: Record<string, { state: ValueState }> = {}
    for (const [id, d] of Object.entries(raw)) {
      const mapped = d?.state ? LEGACY_MAP[d.state] : undefined
      if (mapped) out[id] = { state: mapped }
    }
    if (!rawV2 && Object.keys(out).length) {
      localStorage.setItem(VALUE_KEY, JSON.stringify(out))
    }
    return out
  } catch {
    return {}
  }
}

export function emptyMeta(): DecisionMeta {
  return { groups: {}, scopes: {}, groupScopes: {}, notes: {}, groupNotes: {} }
}

export function loadMeta(): DecisionMeta {
  try {
    const raw = JSON.parse(localStorage.getItem(META_KEY) || '{}') as Partial<DecisionMeta>
    return {
      groups: raw.groups || {},
      scopes: (raw.scopes || {}) as Record<string, Scope>,
      groupScopes: (raw.groupScopes || {}) as Record<string, Scope>,
      notes: raw.notes || {},
      groupNotes: raw.groupNotes || {},
    }
  } catch {
    return emptyMeta()
  }
}

export function saveDecisions(
  decisions: Record<string, { state: ValueState }>,
  meta: DecisionMeta,
) {
  localStorage.setItem(VALUE_KEY, JSON.stringify(decisions))
  localStorage.setItem(META_KEY, JSON.stringify(meta))
}
