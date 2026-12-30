import type { Ref } from 'react'
import type { Option } from './answer'
import styles from './OptionList.module.css'

export type OptionListProps = {
	// One option, or several.
	pick: 'one' | 'several'
	options: Option[]
	picks: string[]
	onPicksChange: (picks: string[]) => void
	// The part of every field's id and name that is this form's own.
	id: string
	// The first option's field, for whoever sends the focus back to the list.
	ref?: Ref<HTMLInputElement>
}

// The options of a question. It goes inside a fieldset, whose legend names the group.
export function OptionList({ pick, options, picks, onPicksChange, id, ref }: OptionListProps) {
	const changed = (option: string, on: boolean) => (pick === 'one' ? [option] : on ? [...picks, option] : picks.filter((picked) => picked !== option))

	return (
		<div>
			{options.map((option, index) => (
				<label key={option.id} className={styles.option}>
					<input
						ref={index === 0 ? ref : undefined}
						type={pick === 'one' ? 'radio' : 'checkbox'}
						name={`${id}-pick`}
						value={option.id}
						checked={picks.includes(option.id)}
						onChange={(event) => onPicksChange(changed(option.id, event.target.checked))}
						aria-labelledby={option.recommended ? `${id}-${option.id} ${id}-${option.id}-recommended` : `${id}-${option.id}`}
						aria-describedby={option.description ? `${id}-${option.id}-leads` : undefined}
					/>
					<span className={styles.words}>
						<span className={styles.label}>
							<span id={`${id}-${option.id}`}>{option.label}</span>
							{option.recommended && <em id={`${id}-${option.id}-recommended`}>Recommended</em>}
						</span>
						{option.description && <small id={`${id}-${option.id}-leads`}>{option.description}</small>}
					</span>
				</label>
			))}
		</div>
	)
}
