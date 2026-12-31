import { useState } from 'react'
import { Ticks } from '../icons'
import { Markdown, type MarkdownProps } from './Markdown'
import styles from './Thread.module.css'

type Sent = { id: number; when: string; at: string }

export type Message =
	// The agent's reply, as HTML the Inbox made. `newPage`: it came with a new version of its page.
	| (Sent & { from: 'agent'; html: string; newPage?: boolean })
	// His follow-up, and whether the session has it.
	| (Sent & { from: 'me'; text: string; delivered: boolean })

export type ThreadProps = Pick<MarkdownProps, 'onImage' | 'onText'> & { messages: Message[] }

function Mine({ text, when, at, delivered }: Extract<Message, { from: 'me' }>) {
	const [was, setWas] = useState(delivered)
	const [landed, setLanded] = useState(false)

	// Its ticks land once, in front of him.
	if (was !== delivered) {
		setWas(delivered)
		setLanded(delivered)
	}

	return (
		<li className={styles.me} data-landed={landed || undefined}>
			<span className="sr-only">You: </span>
			<p>{text}</p>
			<span className={styles.when}>
				<time dateTime={at}>{when}</time>
				<Ticks both={delivered} />
				<span className="sr-only">{delivered ? ', delivered' : ', sent'}</span>
			</span>
		</li>
	)
}

// What he and the agent said about the entry, the oldest first.
export function Thread({ messages, ...files }: ThreadProps) {
	return (
		<section className={styles.thread} aria-label="Conversation">
			<h2>Conversation</h2>
			<ol>
				{messages.map((message) =>
					message.from === 'me' ? (
						<Mine key={message.id} {...message} />
					) : (
						<li key={message.id} className={styles.agent}>
							<span className="sr-only">The agent: </span>
							<Markdown html={message.html} onPanel {...files} />
							{message.newPage && <small>New version of the picture above.</small>}
							<span className={styles.when}>
								<time dateTime={message.at}>{message.when}</time>
							</span>
						</li>
					),
				)}
			</ol>
		</section>
	)
}
