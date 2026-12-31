import { Button } from './Button'
import { Notice } from './Notice'
import styles from './AskMore.module.css'

export type AskMoreProps = {
	// Leave these two out once there is nothing left to answer.
	onMoreInfo?: () => void
	onSimplify?: () => void
	onFollowUp: () => void
	// Which one is on its way.
	asking?: 'more' | 'simpler'
	failure?: string
}

// The ways to ask the agent something without answering. The question stays open.
export function AskMore({ onMoreInfo, onSimplify, onFollowUp, asking, failure }: AskMoreProps) {
	const alone = !onMoreInfo && !onSimplify
	return (
		<div className={styles.asks}>
			<div className={`${styles.buttons} ${alone ? styles.alone : ''}`} role={alone ? undefined : 'group'} aria-label={alone ? undefined : 'Ask before you answer'}>
				{onMoreInfo && (
					<Button onClick={onMoreInfo} busy={asking === 'more'} aria-disabled={Boolean(asking)}>
						{asking === 'more' ? 'Asking…' : 'More info'}
					</Button>
				)}
				{onSimplify && (
					<Button onClick={onSimplify} busy={asking === 'simpler'} aria-disabled={Boolean(asking)}>
						{asking === 'simpler' ? 'Asking…' : 'Simplify'}
					</Button>
				)}
				<Button onClick={onFollowUp}>Ask follow up</Button>
			</div>
			{failure && !asking && <Notice tone="red">{failure}</Notice>}
		</div>
	)
}
