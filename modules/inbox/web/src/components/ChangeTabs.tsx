import styles from './ChangeTabs.module.css'

export type ChangeTabsProps = {
	current: 'entry' | 'commits' | 'changes'
	hrefs: { entry: string; commits: string; changes: string }
	// How many of each, while the change can still be read.
	commits?: number
	files?: number
}

// The three pages of an entry about a change: what it says, its commits, and its diff.
export function ChangeTabs({ current, hrefs, commits, files }: ChangeTabsProps) {
	const tabs = [
		{ is: 'entry', label: 'Entry', count: undefined },
		{ is: 'commits', label: 'Commits', count: commits },
		{ is: 'changes', label: 'Changes', count: files },
	] as const
	return (
		<nav className={styles.tabs} aria-label="Entry views">
			{tabs.map(({ is, label, count }) => (
				<a key={is} href={hrefs[is]} aria-current={current === is ? 'page' : undefined}>
					{label}
					{count !== undefined && <span>{count}</span>}
				</a>
			))}
		</nav>
	)
}
