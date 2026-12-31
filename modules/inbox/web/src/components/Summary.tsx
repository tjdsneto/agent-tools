import { ThumbIcon } from '../icons'
import { Markdown, type MarkdownProps } from './Markdown'
import styles from './Summary.module.css'

export type Rating = 'up' | 'down'

export type SummaryProps = Omit<MarkdownProps, 'onPanel'> & {
	rating: Rating | null
	// Pressing the one that is on takes it off.
	onRate: (rating: Rating | null) => void
	// Why the last press was not saved.
	failure?: string
}

const thumbs = [
	{ rating: 'up', word: 'Good summary' },
	{ rating: 'down', word: 'Bad summary' },
] as const

// Where things are, in a few sentences, and two thumbs to say whether they did their job.
export function Summary({ rating, onRate, failure, ...text }: SummaryProps) {
	return (
		<div>
			<div className={styles.summary}>
				<Markdown {...text} onPanel />
				<div className={styles.rate} role="group" aria-label="Rate this summary">
					{thumbs.map(({ rating: thumb, word }) => (
						<button key={thumb} type="button" aria-pressed={rating === thumb} aria-label={word} title={word} onClick={() => onRate(rating === thumb ? null : thumb)}>
							<ThumbIcon down={thumb === 'down'} />
						</button>
					))}
				</div>
			</div>
			{failure && (
				<p className={styles.failure} role="alert">
					{failure}
				</p>
			)}
		</div>
	)
}
