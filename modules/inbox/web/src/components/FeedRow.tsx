import { useId } from 'react'
import { BlockedIcon } from '../icons'
import { Avatar, type Project } from './Avatar'
import { Chip } from './Chip'
import { CopyId } from './CopyId'
import { SessionChip, type Session } from './SessionChip'
import styles from './FeedRow.module.css'

export type FeedRowProps = {
	id: string
	kind: 'question' | 'report'
	title: string
	href: string
	project: Project
	// Who asked, in the project: "shipper on 0140", or a script's name.
	asker?: string
	session?: Session
	// When it came in: the short text the row shows, and the exact time.
	when: string
	at: string
	urgent?: boolean
	// What stands between an answer and the session that asked.
	trouble?: { is: 'held'; until?: string } | { is: 'not-delivered' } | { is: 'unanswerable' }
	// The label of the option the asker recommends, while the question is open.
	suggested?: string
	// What the person answered.
	answer?: string
	unread?: boolean
	// This entry is the one open beside the list.
	current?: boolean
	// The list holds questions and reports together, so each row says which it is.
	mixed?: boolean
	selected?: boolean
	// Leave it out where rows cannot be picked.
	onSelectedChange?: (selected: boolean) => void
}

// One entry in the list. Its parts keep one order: what it asks, where it stands, where it came from.
export function FeedRow({
	id,
	kind,
	title,
	href,
	project,
	asker,
	session,
	when,
	at,
	urgent,
	trouble,
	suggested,
	answer,
	unread,
	current,
	mixed,
	selected = false,
	onSelectedChange,
}: FeedRowProps) {
	const titleId = useId()
	const dead = trouble?.is === 'unanswerable'
	// A suggestion for a question nobody can answer only invites a click.
	const said = answer ? { by: 'You', text: answer } : suggested && !dead ? { by: 'Suggested', text: suggested } : null
	const stands = urgent || trouble || said

	return (
		<li className={styles.row} data-current={current || undefined} data-selected={selected || undefined} data-dead={dead || undefined}>
			{onSelectedChange && (
				<label className={styles.pick}>
					<input type="checkbox" checked={selected} onChange={(event) => onSelectedChange(event.target.checked)} aria-label={`Select ${id}`} aria-describedby={titleId} />
				</label>
			)}
			<div className={styles.body}>
				<Avatar project={project} kind={mixed ? kind : undefined} faded={dead} />
				<div className={styles.title}>
					<a id={titleId} href={href} aria-current={current ? 'page' : undefined}>
						{unread && (
							<>
								<i className={styles.unread} />
								<span className="sr-only">Unread: </span>
							</>
						)}
						{title}
					</a>
				</div>
				<time className={styles.when} dateTime={at}>
					{when}
				</time>
				{stands && (
					<div className={styles.stands}>
						{urgent && <Chip tone="red">Urgent</Chip>}
						{trouble?.is === 'held' && (
							<Chip tone="amber" dot>
								{trouble.until ? `Held until ~${trouble.until}` : 'Held'}
							</Chip>
						)}
						{trouble?.is === 'not-delivered' && (
							<Chip tone="red" dot>
								Not delivered
							</Chip>
						)}
						{dead && (
							<Chip tone="grey" icon={<BlockedIcon />}>
								Can’t be answered
							</Chip>
						)}
						{said && (
							<span className={styles.said} title={said.text}>
								{said.by}: <b>{said.text}</b>
							</span>
						)}
					</div>
				)}
				<div className={styles.origin}>
					<span className={styles.asker} title={asker ? `${project.name} · ${asker}` : project.name}>
						{project.name}
						{asker && <span className={styles.who}> · {asker}</span>}
					</span>
					{session && <SessionChip {...session} />}
					<CopyId id={id} />
				</div>
			</div>
		</li>
	)
}
