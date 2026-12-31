import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Button } from './Button'
import { Chip } from './Chip'
import { LineComments, type LineComment } from './LineComments'
import { Notice } from './Notice'
import { Ticks } from '../icons'
import styles from './AnsweredCard.module.css'

// Where the answer is, between the Inbox and the session that asked.
export type Delivery =
	// The Inbox has it, and has not started on it or is at it.
	| { is: 'sent'; now?: boolean }
	// No session to send it to: whoever asked comes for it.
	| { is: 'saved'; for: string }
	// `resumed`: the session had ended and came back to read it.
	| { is: 'delivered'; resumed?: boolean }
	// The session has it and will not take it. `command` shows it the answer.
	| { is: 'held'; command: string }
	| { is: 'failed' }

export type AnsweredCardProps = {
	// What was answered, in the words of the options: a line for each one picked. See inWords.
	lines: string[]
	comment?: string | null
	// What he wrote on lines of the change under review.
	lineComments?: LineComment[]
	delivery: Delivery
	// "Telegram", "the web", "the chat".
	from: string
	// When it was answered: the short text shown, and the exact time.
	when: string
	at: string
	// Sends the same answer to the session once more.
	onSendAgain?: () => void
	onDismiss?: () => void
	// Which of the two is on its way to the Inbox, and why the last one did not get there.
	doing?: 'send-again' | 'dismiss'
	failure?: string
	// It took the place of the form he has just sent, so it takes the focus the form had.
	justSent?: boolean
}

const marks: { [Is in Delivery['is']]: (delivery: Extract<Delivery, { is: Is }>) => ReactNode } = {
	sent: ({ now }) => (
		<span className={styles.mark}>
			<Ticks />
			{now ? 'Delivering to the session' : 'Sent, waiting to deliver'}
		</span>
	),
	saved: (delivery) => (
		<span className={styles.mark}>
			<Ticks />
			Saved for {delivery.for} to pick up
		</span>
	),
	delivered: ({ resumed }) => (
		<span className={`${styles.mark} ${styles.delivered}`}>
			<Ticks both />
			{resumed ? 'Delivered, the session resumed to read it' : 'Delivered to the session'}
		</span>
	),
	held: () => (
		<Chip tone="amber" dot>
			Held by the session
		</Chip>
	),
	failed: () => (
		<Chip tone="red" dot>
			Not delivered
		</Chip>
	),
}

// The receipt of an answer: what was said, and whether the session has it.
export function AnsweredCard({ lines, comment, lineComments = [], delivery, from, when, at, onSendAgain, onDismiss, doing, failure, justSent }: AnsweredCardProps) {
	const card = useRef<HTMLElement>(null)
	const [last, setLast] = useState(delivery.is)
	const [landed, setLanded] = useState(false)
	const canSendAgain = delivery.is === 'failed' && Boolean(onSendAgain)
	const canDismiss = (delivery.is === 'held' || delivery.is === 'failed') && Boolean(onDismiss)
	const acts = canSendAgain || canDismiss
	const acted = useRef(acts)

	// It lands once, in front of him: a card that opens already delivered stays still.
	if (last !== delivery.is) {
		setLast(delivery.is)
		setLanded(delivery.is === 'delivered')
	}

	useEffect(() => {
		if (justSent) card.current?.focus({ preventScroll: true })
	}, [justSent])

	// The buttons go once the answer is on its way again, and take the focus with them.
	useLayoutEffect(() => {
		if (acted.current && !acts && document.activeElement === document.body) card.current?.focus({ preventScroll: true })
		acted.current = acts
	}, [acts])

	const mark = marks[delivery.is] as (delivery: Delivery) => ReactNode

	return (
		<section ref={card} tabIndex={-1} className={styles.card} data-landed={landed || undefined} aria-label="Your answer">
			<h2>Your answer</h2>
			{lines.length === 1 ? (
				<p className={styles.answer}>{lines[0]}</p>
			) : (
				<ul className={styles.answer}>
					{lines.map((line) => (
						<li key={line}>{line}</li>
					))}
				</ul>
			)}
			{comment && <p className={styles.comment}>{comment}</p>}
			{lineComments.length > 0 && <LineComments comments={lineComments} />}

			<div className={styles.status}>
				<span role="status">{mark(delivery)}</span>
				<span>
					From {from} · <time dateTime={at}>{when}</time>
				</span>
			</div>

			{delivery.is === 'held' && (
				<p className={styles.why}>
					The session is holding this answer, often because its permission mode is different, so the Inbox stopped trying. Give the answer in that session’s chat, or tell it to run{' '}
					<code>{delivery.command}</code>. Then dismiss this question.
				</p>
			)}
			{delivery.is === 'failed' && (
				<p className={styles.why}>
					The session never picked it up, so it does not know what you answered.
					{onSendAgain && (
						<>
							{' '}
							<b>Send again</b> resumes the session with this answer.
						</>
					)}
				</p>
			)}

			{failure && !doing && <Notice tone="red">{failure}</Notice>}

			{acts && (
				<div className={styles.actions}>
					{canSendAgain && (
						<Button primary onClick={onSendAgain} busy={doing === 'send-again'} aria-disabled={Boolean(doing)}>
							{doing === 'send-again' ? 'Sending…' : 'Send again'}
						</Button>
					)}
					{canDismiss && (
						<Button onClick={onDismiss} busy={doing === 'dismiss'} aria-disabled={Boolean(doing)}>
							{doing === 'dismiss' ? 'Dismissing…' : 'Dismiss'}
						</Button>
					)}
				</div>
			)}
		</section>
	)
}
