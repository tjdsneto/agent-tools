import styles from './EntryLoading.module.css'

// The shape of an entry on its way: its title, the line under it, and its text.
export function EntryLoading() {
	return (
		<div className={styles.loading} role="status">
			<span className="sr-only">Loading…</span>
			<i className={styles.title} />
			<i className={styles.line} />
			<i className={styles.summary} />
			<i />
			<i />
			<i className={styles.short} />
		</div>
	)
}
