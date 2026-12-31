import { Notice } from './Notice'
import styles from './SharedBlocker.module.css'

export type SharedBlockerProps = {
	// What the questions wait on, in the asker's own word for it.
	name: string
	// Every question that waits on it, this one too: the task it holds up, and its page.
	questions: { id: string; task: string; title: string; href: string }[]
}

// Above the answer when it goes to more than this question.
export function SharedBlocker({ name, questions }: SharedBlockerProps) {
	const others = questions.length - 1
	return (
		<Notice tone="blue">
			<p className={styles.words}>
				{others === 1 ? '1 other question waits' : `${others} other questions wait`} on the same blocker (<code>{name}</code>). Your answer goes to all {questions.length}.
			</p>
			<p className={styles.tasks}>
				Blocks{' '}
				{questions.map(({ id, task, title, href }) => (
					<a key={id} href={href} title={title}>
						{task}
					</a>
				))}
			</p>
		</Notice>
	)
}
