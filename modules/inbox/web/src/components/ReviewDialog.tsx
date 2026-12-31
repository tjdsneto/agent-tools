import { useId, useRef, useState } from 'react'
import { Dialog } from './Dialog'
import { reviewTags, verdicts, type Review } from './review'
import styles from './ReviewDialog.module.css'

export type ReviewDialogProps = {
	review: Review
	onReviewChange: (review: Review) => void
	onSave: () => void
	onClose: () => void
	saving?: boolean
	failure?: string
}

// How well the entry read. It is kept to improve the skills that write entries, and calls no agent. The
// person who uses it is one, and reads Portuguese.
export function ReviewDialog({ review, onReviewChange, onSave, onClose, saving, failure }: ReviewDialogProps) {
	const [missing, setMissing] = useState(false)
	const first = useRef<HTMLInputElement>(null)
	const id = useId()

	function change(next: Partial<Review>) {
		if (saving) return
		setMissing(false)
		onReviewChange({ ...review, ...next })
	}

	function save() {
		if (!review.verdict) {
			setMissing(true)
			first.current?.focus()
			return
		}
		onSave()
	}

	return (
		<Dialog
			title="Revisar esta entrada"
			hint="Isto fica guardado para melhorar as skills. Não chama o agente."
			lang="pt-BR"
			submit="Salvar"
			submitting="Salvando…"
			cancel="Cancelar"
			busy={saving}
			failure={failure}
			onSubmit={save}
			onClose={onClose}
		>
			<fieldset className={styles.group} aria-describedby={missing ? `${id}-missing` : undefined}>
				<legend>A entrada se sustentou sozinha?</legend>
				{Object.entries(verdicts).map(([value, label], index) => (
					<label key={value}>
						<input
							ref={index === 0 ? first : undefined}
							type="radio"
							name={`${id}-verdict`}
							value={value}
							checked={review.verdict === value}
							onChange={() => change({ verdict: value as Review['verdict'] })}
						/>
						{label}
					</label>
				))}
				{missing && (
					<p id={`${id}-missing`} className={styles.error}>
						Escolha uma das três, depois salve.
					</p>
				)}
			</fieldset>
			<fieldset className={styles.group}>
				<legend>O que falhou</legend>
				{Object.entries(reviewTags).map(([value, label]) => (
					<label key={value}>
						<input
							type="checkbox"
							value={value}
							checked={review.tags.includes(value)}
							onChange={(event) => change({ tags: event.target.checked ? [...review.tags, value] : review.tags.filter((tag) => tag !== value) })}
						/>
						{label}
					</label>
				))}
			</fieldset>
			<textarea
				className={styles.note}
				rows={3}
				placeholder="O que manter ou mudar"
				aria-label="Nota da revisão"
				value={review.note}
				readOnly={saving}
				onChange={(event) => change({ note: event.target.value })}
			/>
		</Dialog>
	)
}
