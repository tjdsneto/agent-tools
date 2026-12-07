export type Scope = 'global' | 'project' | 'on-demand'
/** Draft intent in the UI — not authorization to change disk. */
export type ValueState = 'enable' | 'disable' | 'uninstall'

export type Group = {
  id: string
  title: string
  scope_proposal: Scope
  reason: string
  skills: string[]
}

export type Skill = {
  id: string
  name: string
  description: string
  surfaces: string[]
  origins: string[]
  invocation_means?: string[]
  variants: number
  occurrences: Array<{
    surface: string
    origin: string
    status: string
    path: string
    canonical: string
    hash?: string
    excerpt?: string
    excerpt_truncated?: boolean
    is_symlink?: boolean
  }>
  adapted_fork?: boolean
}

export type AppData = {
  created_at: string
  scope: string
  skills: Skill[]
  errors?: Array<{ path: string; error: string }>
  warnings?: unknown[]
  counts?: Record<string, number>
  functional_groups: {
    groups: Group[]
    by_name: Record<string, string>
    scope_labels: Record<Scope, string>
  }
  scope_overrides?: Record<string, { scope: Scope; reason: string }>
  export_disclaimer?: string
}

export type DecisionMeta = {
  groups: Record<string, string>
  scopes: Record<string, Scope>
  groupScopes: Record<string, Scope>
  notes: Record<string, string>
  groupNotes: Record<string, string>
}
