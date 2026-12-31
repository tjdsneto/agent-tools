import styles from './ViewTabs.module.css'

export type ViewTab = {
	label: string
	href: string
	current?: boolean
	// How many wait in it, and of what: "questions", "unread".
	count?: number
	of?: string
}

// The Inbox's lists: what to answer, what is new, what ran and what is done.
export function ViewTabs({ tabs }: { tabs: ViewTab[] }) {
	return (
		<nav className={styles.tabs} aria-label="Views">
			{tabs.map(({ label, href, current, count, of }) => (
				<a key={label} href={href} aria-current={current ? 'page' : undefined}>
					{label}
					{Boolean(count) && (
						<>
							<b>{count}</b>
							<span className="sr-only"> {of}</span>
						</>
					)}
				</a>
			))}
		</nav>
	)
}
