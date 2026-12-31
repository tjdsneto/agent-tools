import type { ReactNode } from 'react'
import styles from './Chip.module.css'

export type ChipProps = {
	tone: 'grey' | 'blue' | 'green' | 'amber' | 'red'
	// A dot says the label is the state of a session or of a delivery, right now.
	dot?: boolean
	children: ReactNode
}

export function Chip({ tone, dot, children }: ChipProps) {
	return (
		<span className={`${styles.chip} ${styles[tone]}`}>
			{dot && <i className={styles.dot} />}
			{children}
		</span>
	)
}
