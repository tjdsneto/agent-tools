import { useEffect, useRef } from 'react'
import { Button } from './Button'
import styles from './EntryProblem.module.css'

export type EntryProblemProps =
	// There is no such entry, or there is none any more.
	| { is: 'missing'; id: string; back: string }
	// The Inbox did not give it. `why` is what it said, if it said anything.
	| { is: 'failed'; why?: string; onRetry: () => void; retrying?: boolean }

// In place of an entry that cannot be shown.
export function EntryProblem(problem: EntryProblemProps) {
	const heading = useRef<HTMLHeadingElement>(null)

	// It took the place of what was being read, so reading goes on from here.
	useEffect(() => heading.current?.focus({ preventScroll: true }), [])

	return (
		<section className={styles.problem}>
			<h1 ref={heading} tabIndex={-1}>
				{problem.is === 'missing' ? 'This entry is not in the Inbox' : 'The entry did not load'}
			</h1>
			{problem.is === 'missing' ? (
				<>
					<p>
						There is nothing with the id <code>{problem.id}</code>. It may have been deleted since the page or link you came from was made.
					</p>
					<a href={problem.back}>Back to the Inbox</a>
				</>
			) : (
				<>
					<p>{problem.why ?? 'The Inbox did not reply. It may be restarting.'}</p>
					<Button onClick={problem.onRetry} busy={problem.retrying}>
						{problem.retrying ? 'Trying…' : 'Try again'}
					</Button>
				</>
			)}
		</section>
	)
}
