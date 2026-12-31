import type { ReactNode } from 'react'
import styles from './Notice.module.css'
import spinner from './spinner.module.css'

export type NoticeProps = {
	// blue: something to know. amber: not now. red: something failed, and it is read out at once.
	tone: 'blue' | 'amber' | 'red'
	// What it tells of is still going on.
	busy?: boolean
	children: ReactNode
}

export function Notice({ tone, busy, children }: NoticeProps) {
	return (
		<div className={`${styles.notice} ${styles[tone]} ${busy ? styles.busy : ''}`} role={tone === 'red' ? 'alert' : undefined}>
			{busy && <i className={spinner.spinner} />}
			{children}
		</div>
	)
}
