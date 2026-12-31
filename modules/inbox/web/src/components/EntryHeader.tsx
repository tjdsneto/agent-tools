import type { ReactNode, Ref } from 'react'
import { Avatar, type Project } from './Avatar'
import { Chip } from './Chip'
import { CopyId } from './CopyId'
import { SessionChip, type Session } from './SessionChip'
import { StateChip } from './StateChip'
import styles from './EntryHeader.module.css'

export type EntryHeaderProps = {
	id: string
	title: string
	project: Project
	// What somebody's chat is called. An agent or a script has its name in the session chip.
	chat?: string
	// Who asked.
	session?: Session
	// When it came in: the short text, how long ago, and the exact time.
	when: string
	ago: string
	at: string
	// Said only when it is not ordinary.
	priority?: 'urgent' | 'low'
	// What became of it, when it ended with no answer: "Withdrawn", "Expired".
	ended?: string
	// What can be done to the entry itself, at the end of the line.
	action?: ReactNode
	// The page moves the focus here when it goes from one entry to the next.
	heading?: Ref<HTMLHeadingElement>
}

// The top of an entry: what it asks, then who asked and when, in one line. On a phone it takes two.
export function EntryHeader({ id, title, project, chat, session, when, ago, at, priority, ended, action, heading }: EntryHeaderProps) {
	return (
		<header className={styles.header}>
			{/* The id is beside the heading and not in it, so the heading is read as what it asks. */}
			<div className={styles.title}>
				<CopyId id={id} />{' '}
				<h1 ref={heading} tabIndex={-1}>
					{title}
				</h1>
			</div>
			<div className={styles.line}>
				<div className={styles.who}>
					<Avatar project={project} small />
					<span className={styles.project} title={project.name}>
						{project.name}
					</span>
					{chat && (
						<b className={styles.chat} title={chat}>
							{chat}
						</b>
					)}
					{session && <SessionChip {...session} />}
				</div>
				<div className={styles.facts}>
					{priority === 'urgent' && <StateChip is="urgent" />}
					{ended && <Chip tone="grey">{ended}</Chip>}
					<span className={styles.when}>
						<time dateTime={at}>{when}</time>, {ago}
						{priority === 'low' && ' · low priority'}
					</span>
				</div>
				{action && <div className={styles.action}>{action}</div>}
			</div>
		</header>
	)
}
