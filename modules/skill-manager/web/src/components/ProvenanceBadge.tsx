import type { Skill } from '../types'

const LABEL: Record<string, string> = {
  current: 'atual',
  partial: 'parcial',
  stale: 'atrasada',
  mixed: 'mista',
  no_canonical: 'sem canônica',
  unknown: '?',
}

type Props = {
  skill: Skill
  className?: string
}

export function ProvenanceBadge({ skill, className }: Props) {
  const status = skill.provenance?.vs_canonical
  if (!status) return null
  return (
    <span
      className={`prov-badge prov-${status}${className ? ` ${className}` : ''}`}
      title={skill.provenance?.note || status}
    >
      {LABEL[status] || status}
    </span>
  )
}
