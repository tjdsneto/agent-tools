import type { ButtonHTMLAttributes, MouseEvent } from 'react'
import styles from './Button.module.css'
import spinner from './spinner.module.css'

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
	primary?: boolean
	// What it started is still running: it turns, keeps the focus and takes no second press.
	busy?: boolean
}

export function Button({ primary, busy, className = '', onClick, type = 'button', children, ...rest }: ButtonProps) {
	const still = busy || rest['aria-disabled'] === true

	function press(event: MouseEvent<HTMLButtonElement>) {
		if (still) event.preventDefault()
		else onClick?.(event)
	}

	return (
		<button {...rest} type={type} className={`${styles.button} ${primary ? styles.primary : ''} ${className}`} onClick={press} aria-disabled={still || undefined} data-busy={busy || undefined}>
			{busy && <i className={spinner.spinner} />}
			{children}
		</button>
	)
}
