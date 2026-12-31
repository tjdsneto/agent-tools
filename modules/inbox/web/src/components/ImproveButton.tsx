import { ChevronIcon } from '../icons'
import { MenuButton } from './MenuButton'
import styles from './ImproveButton.module.css'

export type ImproveButtonProps = {
	onImprove: () => void
	// Opens the dialog that asks what to improve.
	onImproveWith: () => void
	// Opens the dialog that asks how the entry read.
	onReview: () => void
	// It is being rewritten now. Saying how it read still works.
	running?: boolean
}

// Has the entry written again: at once, or with a word on what is wrong with it.
export function ImproveButton({ onImprove, onImproveWith, onReview, running }: ImproveButtonProps) {
	return (
		<div className={styles.split} role="group" aria-label="Improve this entry">
			<button type="button" className={styles.main} disabled={running} onClick={onImprove}>
				Improve
			</button>
			<MenuButton
				label="More options"
				className={styles.more}
				face={<ChevronIcon to="down" />}
				items={[
					{ label: 'Improve with feedback…', onSelect: onImproveWith, disabled: running },
					{ label: 'Leave feedback', onSelect: onReview },
				]}
			/>
		</div>
	)
}
