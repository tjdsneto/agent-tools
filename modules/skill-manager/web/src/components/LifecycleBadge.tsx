import { kindOf, lifecycleLabel } from '../lifecycle'
import type { AppData, Skill } from '../types'

type Props = {
  data: AppData
  skill: Skill
  /** Lists hide `unknown` so only classified skills stand out; the detail page shows it. */
  showUnknown?: boolean
}

export function LifecycleBadge({ data, skill, showUnknown = false }: Props) {
  const kind = kindOf(skill)
  if (kind === 'unknown' && !showUnknown) return null
  const label = lifecycleLabel(data, kind)
  return (
    <span
      className={`badge life-badge life-${kind}`}
      title={label.expires && kind !== 'unknown' ? `Ciclo de vida: expira ${label.expires}` : label.description}
    >
      {label.title}
    </span>
  )
}
