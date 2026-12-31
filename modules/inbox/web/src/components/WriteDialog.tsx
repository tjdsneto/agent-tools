import { useEffect, useId, useRef, useState } from 'react'
import { Dialog } from './Dialog'
import styles from './WriteDialog.module.css'

export type WriteDialogProps = {
	title: string
	hint: string
	// The field's name, and what it shows while empty.
	label: string
	placeholder: string
	submit: string
	// Says what to do when it is sent empty.
	missing: string
	// Kept by whoever draws it, so closing it does not lose the words.
	text: string
	onTextChange: (text: string) => void
	onSend: (text: string) => void
	onClose: () => void
	sending?: boolean
	failure?: string
}

// Asks for one text: a follow-up to the agent, or what to improve.
export function WriteDialog({ title, hint, label, placeholder, submit, missing, text, onTextChange, onSend, onClose, sending, failure }: WriteDialogProps) {
	const [empty, setEmpty] = useState(false)
	const field = useRef<HTMLTextAreaElement>(null)
	const id = useId()

	// The dialog's own choice would be its first control; this one has only one thing to do.
	useEffect(() => {
		const element = field.current!
		element.focus()
		element.setSelectionRange(element.value.length, element.value.length)
	}, [])

	function send() {
		if (!text.trim()) {
			setEmpty(true)
			field.current?.focus()
			return
		}
		onSend(text.trim())
	}

	return (
		<Dialog title={title} hint={hint} submit={submit} submitting="Sending…" cancel="Cancel" busy={sending} failure={failure} onSubmit={send} onClose={onClose}>
			<div>
				<textarea
					ref={field}
					className={styles.field}
					rows={4}
					value={text}
					placeholder={placeholder}
					readOnly={sending}
					aria-label={label}
					aria-required
					aria-invalid={empty || undefined}
					aria-describedby={empty ? id : undefined}
					onChange={(event) => {
						setEmpty(false)
						onTextChange(event.target.value)
					}}
				/>
				{empty && (
					<p id={id} className={styles.error}>
						{missing}
					</p>
				)}
			</div>
		</Dialog>
	)
}
