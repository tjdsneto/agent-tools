import type { ReactNode } from 'react'
import styles from './Notice.module.css'

export type NoticeProps = {
	// blue: something to know. amber: not now. red: something failed, and it is read out at once.
	tone: 'blue' | 'amber' | 'red'
	children: ReactNode
}

export function Notice({ tone, children }: NoticeProps) {
	return (
		<div className={`${styles.notice} ${styles[tone]}`} role={tone === 'red' ? 'alert' : undefined}>
			{children}
		</div>
	)
}
