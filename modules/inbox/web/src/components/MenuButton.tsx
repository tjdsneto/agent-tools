import type { ReactNode } from 'react'
import { Popover } from './Popover'
import styles from './MenuButton.module.css'

export type MenuItem = {
	label: string
	onSelect: () => void
	// The key that does the same, for the tooltip.
	shortcut?: string
	disabled?: boolean
}

export type MenuButtonProps = {
	label: string
	face: ReactNode
	className?: string
	items: MenuItem[]
}

// A button with a short list of actions under it.
export function MenuButton({ label, face, className, items }: MenuButtonProps) {
	return (
		<Popover label={label} face={face} className={className}>
			{(close) => (
				<ul className={styles.items}>
					{items.map(({ label, onSelect, shortcut, disabled }) => (
						<li key={label}>
							<button
								type="button"
								disabled={disabled}
								title={shortcut ? `${label} (${shortcut})` : undefined}
								onClick={() => {
									// The button has the focus again first, so a dialog opened from here gives it back there.
									close()
									onSelect()
								}}
							>
								{label}
							</button>
						</li>
					))}
				</ul>
			)}
		</Popover>
	)
}
