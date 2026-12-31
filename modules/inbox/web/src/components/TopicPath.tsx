import styles from './TopicPath.module.css'

// Where a report belongs: the topics above it, the widest first.
export function TopicPath({ topics }: { topics: string[] }) {
	return (
		<nav className={styles.path} aria-label="Topic">
			<ol>
				{topics.map((topic, index) => (
					<li key={index}>{topic}</li>
				))}
			</ol>
		</nav>
	)
}
