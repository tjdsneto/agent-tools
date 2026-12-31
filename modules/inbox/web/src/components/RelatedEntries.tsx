import { Ticks } from '../icons'
import { Chip, type ChipProps } from './Chip'
import styles from './RelatedEntries.module.css'

export type RelatedEntry = {
	id: string
	title: string
	href: string
	ago: string
	at: string
	// Where it stands. An open question says nothing.
	state?: { text: string; tone: ChipProps['tone']; ticks?: 'one' | 'two' }
}

export type RelatedEntriesProps = {
	// What they have in common with this one: "On this topic", "On this issue".
	label: string
	entries: RelatedEntry[]
}

export function RelatedEntries({ label, entries }: RelatedEntriesProps) {
	return (
		<section className={styles.related} aria-label={label}>
			<h2>{label}</h2>
			<ul>
				{entries.map(({ id, title, href, ago, at, state }) => (
					<li key={id}>
						<a href={href}>
							<b>{title}</b>
							<span className={styles.end}>
								{state && (
									<Chip tone={state.tone} dot={!state.ticks && state.tone !== 'grey' && state.tone !== 'blue'}>
										{state.ticks && <Ticks both={state.ticks === 'two'} />}
										{state.text}
									</Chip>
								)}
								<time dateTime={at}>{ago}</time>
							</span>
						</a>
					</li>
				))}
			</ul>
		</section>
	)
}
