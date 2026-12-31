import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import styles from './Popover.module.css'

export type PopoverProps = {
	// The button's name, and its tooltip when that says more.
	label: string
	title?: string
	// What the button shows, and how it looks.
	face: ReactNode
	className?: string
	disabled?: boolean
	// What it opens. `close` gives the focus back to the button.
	children: (close: () => void) => ReactNode
}

// A button that opens a small panel under itself. It closes on Escape, on a press outside and when the
// focus goes on to something else.
export function Popover({ label, title, face, className = '', disabled, children }: PopoverProps) {
	const [open, setOpen] = useState(false)
	const box = useRef<HTMLDivElement>(null)
	const [button, setButton] = useState<HTMLButtonElement | null>(null)
	const id = useId()

	function close() {
		button?.focus()
		setOpen(false)
	}

	useEffect(() => {
		if (!open) return
		const pressed = (event: PointerEvent) => {
			if (!box.current?.contains(event.target as Node)) setOpen(false)
		}
		// A press inside the agent's frame reaches only that frame, and takes the focus from this page.
		const left = () => setOpen(false)
		document.addEventListener('pointerdown', pressed)
		window.addEventListener('blur', left)
		return () => {
			document.removeEventListener('pointerdown', pressed)
			window.removeEventListener('blur', left)
		}
	}, [open])

	return (
		<div
			ref={box}
			className={styles.box}
			onKeyDown={(event) => {
				if (event.key !== 'Escape' || !open) return
				event.stopPropagation()
				close()
			}}
			onBlur={(event) => {
				if (event.relatedTarget && !box.current?.contains(event.relatedTarget)) setOpen(false)
			}}
		>
			<button
				ref={setButton}
				type="button"
				className={className}
				aria-label={label}
				title={title ?? label}
				aria-expanded={open}
				aria-controls={open ? id : undefined}
				disabled={disabled}
				onClick={() => setOpen(!open)}
			>
				{face}
			</button>
			{open && (
				<div id={id} className={styles.panel}>
					{children(close)}
				</div>
			)}
		</div>
	)
}
