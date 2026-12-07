import { Link } from 'react-router-dom'
import { VALUE_LABELS, VALUE_STATES } from '../decisions'
import type { ValueState } from '../types'

type Props = {
  name: string
  skillId: string
  state?: ValueState
  onChange: (next: ValueState | null) => void
  compact?: boolean
}

export function DecisionButtons({ name, skillId, state, onChange, compact }: Props) {
  return (
    <div
      className={`decisions${compact ? ' decisions-compact' : ''}`}
      role="group"
      aria-label={`Ações para ${name}`}
    >
      {VALUE_STATES.map((v) => (
        <button
          key={v}
          type="button"
          data-value={v}
          aria-pressed={state === v}
          onClick={() => onChange(state === v ? null : v)}
        >
          {VALUE_LABELS[v]}
        </button>
      ))}
      <Link
        className="decision-link"
        to={`/skills/${encodeURIComponent(skillId)}`}
        data-value="review"
      >
        Revisar
      </Link>
      {state && (
        <button type="button" onClick={() => onChange(null)}>
          Limpar
        </button>
      )}
    </div>
  )
}
