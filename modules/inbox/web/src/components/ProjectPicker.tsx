import { ChevronIcon } from '../icons'
import styles from './ProjectPicker.module.css'

export type ProjectPickerProps = {
	projects: { key: string; name: string; registered: boolean }[]
	// The one picked, or nothing for all of them.
	value: string | null
	onChange: (key: string | null) => void
}

const all = ''

// Which project the whole Inbox shows. The pick lasts until another is made.
export function ProjectPicker({ projects, value, onChange }: ProjectPickerProps) {
	const groups = [
		{ label: 'Registered', projects: projects.filter(({ registered }) => registered) },
		{ label: 'Unregistered', projects: projects.filter(({ registered }) => !registered) },
	]
	return (
		<span className={styles.picker} data-on={value ? true : undefined}>
			<select aria-label="Project" title="Project" value={value ?? all} onChange={(event) => onChange(event.target.value || null)}>
				<option value={all}>All projects</option>
				{groups.map(
					({ label, projects }) =>
						projects.length > 0 && (
							<optgroup key={label} label={label}>
								{projects.map(({ key, name }) => (
									<option key={key} value={key}>
										{name}
									</option>
								))}
							</optgroup>
						),
				)}
			</select>
			<ChevronIcon to="down" />
		</span>
	)
}
