export type Scope = 'global' | 'project' | 'on-demand'
/** Draft intent in the UI — not authorization to change disk. */
export type ValueState = 'enable' | 'disable' | 'uninstall'

/** What makes a skill obsolete (ana 0126); `unknown` until data/lifecycle.json has an entry. */
export type LifecycleKind = 'scaffold' | 'knowledge' | 'taste' | 'unknown'

export type LifecycleLabel = {
  id: LifecycleKind
  title: string
  expires: string
  description: string
}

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
  lifecycle?: { kind: LifecycleKind; why: string | null }
  provenance?: {
    proposed_canonical?: {
      kind: string
      path: string
      skill_sha256?: string | null
      tree_digest16?: string | null
      file_count?: number | null
    } | null
    vs_canonical: string
    content_variants: Array<{ skill_sha256: string; installations: string[] }>
    destinations: Array<{
      path: string
      surfaces: string[]
      origins: string[]
      skill_sha256?: string | null
      tree_digest16?: string | null
      file_count?: number | null
      vs_canonical: string
    }>
    note?: string
  }
}

export type AppData = {
  created_at: string
  scope: string
  skills: Skill[]
  supported_surfaces?: string[]
  roots?: Array<{ path: string; surface: string; origin: string; status: string }>
  errors?: Array<{ path: string; error: string }>
  warnings?: unknown[]
  counts?: Record<string, number>
  functional_groups: {
    groups: Group[]
    by_name: Record<string, string>
    scope_labels: Record<Scope, string>
  }
  scope_overrides?: Record<string, { scope: Scope; reason: string }>
  lifecycle_kinds?: LifecycleLabel[]
  export_disclaimer?: string
}

export type DecisionMeta = {
  groups: Record<string, string>
  scopes: Record<string, Scope>
  groupScopes: Record<string, Scope>
  notes: Record<string, string>
  groupNotes: Record<string, string>
}
