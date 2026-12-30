import type { ReactNode } from 'react'
import styles from './Notice.module.css'

export type NoticeProps = {
	// amber: not now. red: something failed, and it is read out at once.
	tone: 'amber' | 'red'
	children: ReactNode
}

export function Notice({ tone, children }: NoticeProps) {
	return (
		<p className={`${styles.notice} ${styles[tone]}`} role={tone === 'red' ? 'alert' : undefined}>
			{children}
		</p>
	)
}
