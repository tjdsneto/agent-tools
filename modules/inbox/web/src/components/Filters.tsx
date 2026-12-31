import { FilterIcon } from '../icons'
import { Button } from './Button'
import { Popover } from './Popover'
import pill from './pill.module.css'
import styles from './Filters.module.css'

export type FilterField = {
	key: string
	label: string
	value: string
	options: { value: string; label: string }[]
}

export type FiltersProps = {
	fields: FilterField[]
	// How many narrow the list further than its own view does.
	on: number
	// It applies at once.
	onChange: (key: string, value: string) => void
	onClear: () => void
}

// What the list is narrowed to, and its order.
export function Filters({ fields, on, onChange, onClear }: FiltersProps) {
	return (
		<Popover
			label={on ? `Filters, ${on} on` : 'Filters'}
			title="Filters"
			className={`${pill.pill} ${styles.button} ${on ? styles.on : ''}`}
			face={
				<>
					<FilterIcon />
					{on > 0 && <b>{on}</b>}
				</>
			}
		>
			{() => (
				<div className={styles.panel} role="group" aria-label="Filters">
					{fields.map(({ key, label, value, options }) => (
						<label key={key}>
							{label}
							<select value={value} onChange={(event) => onChange(key, event.target.value)}>
								{options.map((option) => (
									<option key={option.value} value={option.value}>
										{option.label}
									</option>
								))}
							</select>
						</label>
					))}
					{on > 0 && <Button onClick={onClear}>Clear</Button>}
				</div>
			)}
		</Popover>
	)
}
