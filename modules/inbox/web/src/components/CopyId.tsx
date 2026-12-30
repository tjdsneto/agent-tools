import { useEffect, useState } from 'react'
import { CheckIcon, CopyIcon } from '../icons'
import styles from './CopyId.module.css'

// The Inbox is also opened at a plain http address on the private network, where the browser has no
// clipboard API.
async function copy(text: string): Promise<boolean> {
	try {
		await navigator.clipboard.writeText(text)
		return true
	} catch {
		const field = document.createElement('textarea')
		const focused = document.activeElement
		field.value = text
		field.style.position = 'fixed'
		field.style.opacity = '0'
		document.body.append(field)
		field.select()
		const done = document.execCommand('copy')
		field.remove()
		if (focused instanceof HTMLElement) focused.focus()
		return done
	}
}

// An entry's id, which copies itself when pressed.
export function CopyId({ id }: { id: string }) {
	const [result, setResult] = useState<'copied' | 'failed' | null>(null)

	useEffect(() => {
		if (!result) return
		const timer = setTimeout(() => setResult(null), 1500)
		return () => clearTimeout(timer)
	}, [result])

	return (
		<>
			<button type="button" className={styles.copy} aria-label={`Copy ${id}`} onClick={async () => setResult((await copy(id)) ? 'copied' : 'failed')}>
				<span className={styles.id}>{id}</span>
				{/* The icon gives way to the tick in the same box, so nothing beside it moves. */}
				<span className={result === 'copied' ? styles.done : styles.icon}>{result === 'copied' ? <CheckIcon /> : <CopyIcon />}</span>
			</button>
			<span className="sr-only" role="status">
				{result === 'copied' && `${id} copied`}
				{result === 'failed' && `${id} could not be copied`}
			</span>
		</>
	)
}
