import styles from './StaleToast.module.css'

export type StaleToastProps = {
	onReload: () => void
	// Leaves room for the answer's buttons, which stay at the bottom of a phone.
	raised?: boolean
}

// The entry changed while he was typing or using it, so it waits for him.
export function StaleToast({ onReload, raised }: StaleToastProps) {
	return (
		<div className={`${styles.toast} ${raised ? styles.raised : ''}`} role="status">
			This page changed.
			<button type="button" onClick={onReload}>
				Reload
			</button>
		</div>
	)
}
