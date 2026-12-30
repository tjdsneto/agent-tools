import type { ReactNode } from 'react'
import styles from './Chip.module.css'

type ChipProps = {
	tone: 'grey' | 'blue' | 'green' | 'amber' | 'red'
	// A dot says the label is the state of a session or of a delivery, right now.
	dot?: boolean
	icon?: ReactNode
	children: ReactNode
}

export function Chip({ tone, dot, icon, children }: ChipProps) {
	return (
		<span className={`${styles.chip} ${styles[tone]}`}>
			{dot && <i className={styles.dot} />}
			{icon}
			{children}
		</span>
	)
}
