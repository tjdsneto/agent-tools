import { useId, useLayoutEffect, useRef, type FormEvent, type ReactNode } from 'react'
import { Button } from './Button'
import { Notice } from './Notice'
import styles from './Dialog.module.css'

export type DialogProps = {
	title: string
	hint?: string
	// The language of its words, when it is not the page's.
	lang?: string
	// What the two buttons say, and what the first says while its work is on the way.
	submit: string
	submitting: string
	cancel: string
	busy?: boolean
	// Why the last try did not go through. What was written stays.
	failure?: string
	onSubmit: () => void
	onClose: () => void
	children: ReactNode
}

// A short form over the page. It is open while it is drawn. Closing it gives the focus back to what
// opened it; whoever draws it keeps what was typed, so opening it again shows the same words.
export function Dialog({ title, hint, lang, submit, submitting, cancel, busy, failure, onSubmit, onClose, children }: DialogProps) {
	const dialog = useRef<HTMLDialogElement>(null)
	const pressedOutside = useRef(false)
	const id = useId()

	useLayoutEffect(() => {
		const element = dialog.current!
		element.showModal()
		return () => element.close()
	}, [])

	function send(event: FormEvent) {
		event.preventDefault()
		if (!busy) onSubmit()
	}

	return (
		<dialog
			ref={dialog}
			className={styles.dialog}
			lang={lang}
			aria-labelledby={`${id}-title`}
			aria-describedby={hint ? `${id}-hint` : undefined}
			onCancel={(event) => {
				event.preventDefault()
				if (!busy) onClose()
			}}
			// Only a press that starts and ends outside: selecting text and letting go out there is not one.
			onPointerDown={(event) => (pressedOutside.current = event.target === event.currentTarget)}
			onClick={(event) => {
				if (event.target === event.currentTarget && pressedOutside.current && !busy) onClose()
			}}
		>
			<form onSubmit={send} noValidate aria-busy={busy || undefined}>
				<h2 id={`${id}-title`}>{title}</h2>
				{hint && (
					<p id={`${id}-hint`} className={styles.hint}>
						{hint}
					</p>
				)}
				{children}
				{failure && !busy && <Notice tone="red">{failure}</Notice>}
				<div className={styles.actions}>
					<Button onClick={onClose} aria-disabled={busy}>
						{cancel}
					</Button>
					<Button type="submit" primary busy={busy}>
						{busy ? submitting : submit}
					</Button>
				</div>
			</form>
		</dialog>
	)
}
