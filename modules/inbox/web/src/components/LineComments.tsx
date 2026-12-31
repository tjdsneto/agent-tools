import styles from './LineComments.module.css'

export type LineComment = {
	id: string
	// The file and its lines: "src/import.py:12–14".
	place: string
	text: string
	// Its lines in the diff.
	href?: string
}

// What he wrote on lines of the change under review. They go with the answer.
export function LineComments({ comments }: { comments: LineComment[] }) {
	return (
		<div className={styles.comments}>
			<p>{comments.length === 1 ? '1 line comment' : `${comments.length} line comments`}</p>
			<ul>
				{comments.map(({ id, place, text, href }) => (
					<li key={id}>
						{href ? (
							<a href={href}>
								<code>{place}</code>
							</a>
						) : (
							<code>{place}</code>
						)}{' '}
						{text}
					</li>
				))}
			</ul>
		</div>
	)
}
