import { useEffect, useId, useRef, useState, type FormEvent, type Ref } from 'react'
import { answerOf, other, ranked, reviseLabel, wordsAnswer, type Answer, type Control, type Draft, type Missing, type Option } from './answer'
import { Button } from './Button'
import { LineComments, type LineComment } from './LineComments'
import { Notice } from './Notice'
import { OptionList } from './OptionList'
import styles from './AnswerForm.module.css'

export type AnswerFormProps = {
	question: string
	control: Control
	// Kept by the page, by entry: going to another question and back must not lose or mix what was typed.
	draft: Draft
	onDraftChange: (draft: Draft) => void
	onAnswer: (answer: Answer) => void
	// The answer on its way to the Inbox.
	sending?: Answer
	// Why the last try did not go through. What was picked and typed stays.
	failure?: string
	// Why it cannot be answered right now. The form shows and does nothing.
	locked?: string
	// What he wrote on lines of the change under review, which goes with the answer.
	lineComments?: LineComment[]
}

const otherOption: Option = { id: other, label: 'Other', description: 'None of these. What you write below is the answer.' }

// The form that answers a question, whatever it asks for. A page that goes from one question to the
// next gives it the entry's id as its key, so an error does not follow him there.
export function AnswerForm({ question, control, draft, onDraftChange, onAnswer, sending, failure, locked, lineComments = [] }: AnswerFormProps) {
	const [missing, setMissing] = useState<Missing | null>(null)
	const id = useId()
	const firstOption = useRef<HTMLInputElement>(null)
	const words = useRef<HTMLInputElement & HTMLTextAreaElement>(null)
	const error = useRef<HTMLParagraphElement>(null)
	const isAnswer = wordsAnswer(control, draft)
	const commented = lineComments.length > 0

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
		const pressed = ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null)?.value
		const answer = answerOf(control, draft, pressed === 'revise' ? 'revise' : 'approve', commented)
		if ('field' in answer) {
			setMissing(answer)
			const field = answer.field === 'picks' ? firstOption : words
			field.current?.focus()
			return
		}
		setMissing(null)
		onAnswer(answer)
	}

	const hint = isAnswer
		? undefined
		: control.type === 'approve' && !commented
			? `Optional, except to ${reviseLabel(control).toLowerCase()}`
			: control.type === 'choice' && !draft.picks.length
				? 'Optional. On its own, it is the answer.'
				: 'Optional'

	const errorText = missing && (
		<p ref={error} id={`${id}-error`} className={styles.error}>
			{missing.message}
		</p>
	)

	const field = {
		id: `${id}-words`,
		className: styles.field,
		value: draft.words,
		onChange: (event: { target: { value: string } }) => change({ words: event.target.value }),
		readOnly: Boolean(sending),
		'aria-required': isAnswer || undefined,
		'aria-invalid': missing?.field === 'words' || undefined,
		'aria-describedby': missing?.field === 'words' ? `${id}-error` : hint && `${id}-hint`,
	}

	const heading = (
		<>
			Your answer<span className="sr-only">: {question}</span>
		</>
	)

	return (
		<form className={styles.form} onSubmit={send} noValidate aria-busy={Boolean(sending) || undefined}>
			{locked && <Notice tone="amber">{locked}</Notice>}
			<fieldset disabled={Boolean(locked)} aria-describedby={missing?.field === 'picks' ? `${id}-error` : undefined}>
				<legend>{control.type === 'text' ? <label htmlFor={field.id}>{heading}</label> : heading}</legend>

				{(control.type === 'choice' || control.type === 'multi') && (
					<div className={styles.options}>
						<OptionList
							ref={firstOption}
							id={id}
							pick={control.type === 'choice' ? 'one' : 'several'}
							options={
								control.type === 'choice'
									? [...ranked(control.options), ...(control.options.some((option) => option.id === other) ? [] : [otherOption])]
									: ranked(control.options)
							}
							picks={draft.picks}
							onPicksChange={(picks) => change({ picks })}
						/>
						{missing?.field === 'picks' && errorText}
					</div>
				)}

				{commented && (
					<div className={styles.said}>
						<LineComments comments={lineComments} />
					</div>
				)}

				<div className={styles.words}>
					{control.type !== 'text' && <label htmlFor={field.id}>{isAnswer ? 'In your own words' : 'Comment'}</label>}
					{hint && (
						<span id={`${id}-hint`} className={styles.hint}>
							{hint}
						</span>
					)}
					{control.type === 'text' && !control.long ? (
						<input ref={words} type="text" autoComplete="off" {...field} />
					) : (
						<textarea ref={words as Ref<HTMLTextAreaElement>} rows={control.type === 'text' ? 4 : 2} {...field} />
					)}
					{missing?.field === 'words' && errorText}
				</div>

				{failure && !sending && <Notice tone="red">{failure}</Notice>}

				<div className={styles.send}>
					{control.type === 'approve' ? (
						(['approve', 'revise'] as const).map((value) => (
							<Button key={value} type="submit" value={value} primary={value === 'approve'} busy={sending?.value === value} aria-disabled={Boolean(sending)}>
								{sending?.value === value ? 'Sending…' : value === 'approve' ? 'Approve' : reviseLabel(control)}
							</Button>
						))
					) : (
						<Button type="submit" primary busy={Boolean(sending)}>
							{sending ? 'Sending…' : 'Send answer'}
						</Button>
					)}
				</div>
				<p role="status" className="sr-only">
					{sending && 'Sending your answer…'}
				</p>
			</fieldset>
		</form>
	)
}
