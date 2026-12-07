import { VALUE_LABELS, VALUE_STATES } from '../decisions'
import type { ValueState } from '../types'

type Props = {
  name: string
  state?: ValueState
  onChange: (next: ValueState | null) => void
  compact?: boolean
}

export function DecisionButtons({ name, state, onChange, compact }: Props) {
  return (
    <div
      className={`decisions${compact ? ' decisions-compact' : ''}`}
      role="group"
      aria-label={`Intenção para ${name}`}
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
      {state && (
        <button type="button" onClick={() => onChange(null)}>
          Limpar
        </button>
      )}
    </div>
  )
}
