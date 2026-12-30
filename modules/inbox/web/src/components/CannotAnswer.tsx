import { Button } from './Button'
import { Notice } from './Notice'
import styles from './CannotAnswer.module.css'

export type CannotAnswerProps = {
	onDismiss: () => void
	dismissing?: boolean
	// Why the last try to dismiss it did not go through.
	failure?: string
}

// Takes the place of the answer form when no session is left to hear the answer.
export function CannotAnswer({ onDismiss, dismissing, failure }: CannotAnswerProps) {
	return (
		<section className={styles.panel}>
			<div className={styles.words}>
				<h2>This question can’t be answered any more</h2>
				<p>The session that asked it is gone, so your answer would not reach it.</p>
			</div>
			{failure && !dismissing && <Notice tone="red">{failure}</Notice>}
			<Button onClick={onDismiss} busy={dismissing}>
				{dismissing ? 'Dismissing…' : 'Dismiss'}
			</Button>
		</section>
	)
}
