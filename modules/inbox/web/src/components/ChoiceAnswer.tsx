import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { answerOf, other, ranked, type Answer, type Draft, type Missing, type Option } from './choice'
import styles from './ChoiceAnswer.module.css'

export type ChoiceAnswerProps = {
	question: string
	options: Option[]
	// Kept by the page, by entry: going to another question and back must not lose or mix what was typed.
	draft: Draft
	onDraftChange: (draft: Draft) => void
	onAnswer: (answer: Answer) => void
	sending?: boolean
	// Why the last try did not go through. What was picked and typed stays.
	failure?: string
	// Why it cannot be answered right now. The form shows and does nothing.
	locked?: string
}

// The form that answers a question with a list of options.
export function ChoiceAnswer({ question, options, draft, onDraftChange, onAnswer, sending = false, failure, locked }: ChoiceAnswerProps) {
	const [missing, setMissing] = useState<Missing | null>(null)
	const id = useId()
	const firstRadio = useRef<HTMLInputElement>(null)
	const comment = useRef<HTMLTextAreaElement>(null)
	const error = useRef<HTMLParagraphElement>(null)
	const writes = draft.pick === other

	// The focus is on the field by now, and its error is under it, maybe past the edge of the screen.
	useEffect(() => {
		error.current?.scrollIntoView({ block: 'nearest' })
	}, [missing])

	function change(next: Partial<Draft>) {
		// What is being sent is already set.
		if (sending) return
		setMissing(null)
		onDraftChange({ ...draft, ...next })
	}

	function send(event: FormEvent) {
		event.preventDefault()
		if (sending || locked) return
		const answer = answerOf(draft)
		if ('field' in answer) {
			setMissing(answer)
			const field = answer.field === 'pick' ? firstRadio : comment
			field.current?.focus()
			return
		}
		setMissing(null)
		onAnswer(answer)
	}

	const choices: Option[] = [...ranked(options), { id: other, label: 'Other', description: 'None of these. What you write below is the answer.' }]
	const errorText = missing && (
		<p ref={error} id={`${id}-error`} className={styles.error}>
			{missing.message}
		</p>
	)

	return (
		<form className={styles.form} onSubmit={send} noValidate aria-busy={sending || undefined}>
			{locked && <p className={`${styles.notice} ${styles.warn}`}>{locked}</p>}
			<fieldset disabled={Boolean(locked)} aria-describedby={missing?.field === 'pick' ? `${id}-error` : undefined}>
				<legend>
					Your answer<span className="sr-only">: {question}</span>
				</legend>
				{choices.map((option, index) => (
					<label key={option.id} className={styles.option}>
						<input
							ref={index === 0 ? firstRadio : undefined}
							type="radio"
							name={`${id}-pick`}
							value={option.id}
							checked={draft.pick === option.id}
							onChange={() => change({ pick: option.id })}
							aria-labelledby={option.recommended ? `${id}-${option.id} ${id}-recommended` : `${id}-${option.id}`}
							aria-describedby={option.description ? `${id}-${option.id}-leads` : undefined}
						/>
						<span className={styles.words}>
							<span className={styles.label}>
								<span id={`${id}-${option.id}`}>{option.label}</span>
								{option.recommended && <em id={`${id}-recommended`}>Recommended</em>}
							</span>
							{option.description && <small id={`${id}-${option.id}-leads`}>{option.description}</small>}
						</span>
					</label>
				))}
				{missing?.field === 'pick' && errorText}
			</fieldset>

			<div className={styles.comment}>
				<label htmlFor={`${id}-comment`}>{writes ? 'In your own words' : 'Comment'}</label>
				{!writes && (
					<span id={`${id}-hint`} className={styles.hint}>
						{draft.pick ? 'Optional' : 'Optional. On its own, it is the answer.'}
					</span>
				)}
				<textarea
					ref={comment}
					id={`${id}-comment`}
					rows={2}
					value={draft.comment}
					onChange={(event) => change({ comment: event.target.value })}
					readOnly={sending}
					disabled={Boolean(locked)}
					aria-required={writes || undefined}
					aria-invalid={missing?.field === 'comment' || undefined}
					aria-describedby={missing?.field === 'comment' ? `${id}-error` : writes ? undefined : `${id}-hint`}
				/>
				{missing?.field === 'comment' && errorText}
			</div>

			{failure && !sending && (
				<p className={`${styles.notice} ${styles.err}`} role="alert">
					{failure}
				</p>
			)}

			<div className={styles.send}>
				{/* It keeps the focus while it sends, so it is not disabled then. */}
				<button type="submit" disabled={Boolean(locked)} aria-disabled={sending || undefined}>
					{sending && <i className={styles.spinner} />}
					{sending ? 'Sending…' : 'Send answer'}
				</button>
			</div>
		</form>
	)
}
