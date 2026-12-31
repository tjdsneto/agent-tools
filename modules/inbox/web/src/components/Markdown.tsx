import { useLayoutEffect, useRef, type MouseEvent } from 'react'
import styles from './Markdown.module.css'

// A file of the entry, as a link to it says: its name, its address and how big it is.
export type FileLink = { name: string; url: string; size?: number }

export type MarkdownProps = {
	// Made by the Inbox from the agent's Markdown. Whatever HTML the agent wrote is in it as plain text.
	html: string
	// It sits on a grey panel, so what is grey on the page is white here.
	onPanel?: boolean
	// A press on a picture, or on a link to a text file, that the page can show without leaving.
	onImage?: (image: FileLink) => void
	onText?: (file: FileLink) => void
}

// The only place in the app that puts HTML on the page, and a lint rule keeps it so.
export function Markdown({ html, onPanel, onImage, onText }: MarkdownProps) {
	const box = useRef<HTMLDivElement>(null)

	// A table wider than the page scrolls on its own, so the keyboard must be able to reach it.
	useLayoutEffect(() => {
		const tables = [...box.current!.querySelectorAll('table')]
		const reach = () => {
			for (const table of tables) {
				if (table.scrollWidth > table.clientWidth) table.tabIndex = 0
				else table.removeAttribute('tabindex')
			}
		}
		reach()
		const seen = new ResizeObserver(reach)
		for (const table of tables) seen.observe(table)
		return () => seen.disconnect()
	}, [html])

	function press(event: MouseEvent) {
		// With a key held the browser opens the link its own way.
		if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
		const link = (event.target as Element).closest<HTMLAnchorElement>('a[data-image], a[data-artifact]')
		if (!link) return
		const { image, imageSize, artifact, artifactSize } = link.dataset
		const open = image === undefined ? onText : onImage
		if (!open) return
		event.preventDefault()
		const size = Number.parseInt(imageSize ?? artifactSize ?? '', 10)
		open({ name: image ?? artifact ?? '', url: link.getAttribute('href') ?? '', size: Number.isFinite(size) ? size : undefined })
	}

	return <div ref={box} className={`${styles.markdown} ${onPanel ? styles.onPanel : ''}`} onClick={press} dangerouslySetInnerHTML={{ __html: html }} />
}
