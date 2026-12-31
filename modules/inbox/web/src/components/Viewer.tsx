import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Button } from './Button'
import type { FileLink } from './Markdown'
import { Notice } from './Notice'
import { sizeInWords } from './size'
import styles from './Viewer.module.css'

type FrameProps = { name: string; info?: string; wide?: boolean; link?: string; onClose: () => void; children: ReactNode }

// The window both kinds of file open in: its name, a line about it, and the way out.
function Window({ name, info, wide, link, onClose, children }: FrameProps) {
	const dialog = useRef<HTMLDialogElement>(null)
	const id = useId()

	useLayoutEffect(() => {
		const element = dialog.current!
		element.showModal()
		return () => element.close()
	}, [])

	return (
		<dialog
			ref={dialog}
			className={`${styles.viewer} ${wide ? styles.wide : ''}`}
			aria-labelledby={id}
			onCancel={(event) => {
				event.preventDefault()
				onClose()
			}}
			onClick={(event) => event.target === event.currentTarget && onClose()}
		>
			<div className={styles.head}>
				<div className={styles.about}>
					<h2 id={id}>{name}</h2>
					{info && <p>{info}</p>}
				</div>
				<div className={styles.ways}>
					{link && (
						<a href={link} target="_blank" rel="noopener">
							Open in new tab
						</a>
					)}
					<Button onClick={onClose}>Close</Button>
				</div>
			</div>
			{children}
		</dialog>
	)
}

export type ImageViewerProps = { image: FileLink; onClose: () => void }

// A picture of the entry, over the page. It opens at the size it fits in, unless that is too small to
// read; a press goes from one size to the other.
export function ImageViewer({ image, onClose }: ImageViewerProps) {
	const [fitted, setFitted] = useState(true)
	const [failed, setFailed] = useState(false)
	const room = useRef<HTMLDivElement>(null)
	const size = image.size ? sizeInWords(image.size) : ''
	const info = [size, !failed && (fitted ? 'Fitted · tap for actual size' : 'Actual size · tap to fit')].filter(Boolean).join(' · ')

	return (
		<Window name={image.name} info={info} wide link={image.url} onClose={onClose}>
			<div ref={room} className={styles.room}>
				{failed ? (
					<Notice tone="amber">The picture did not load. Try Open in new tab.</Notice>
				) : (
					<button type="button" className={fitted ? styles.fitted : styles.own} aria-label={fitted ? 'Show actual size' : 'Fit to the window'} onClick={() => setFitted(!fitted)}>
						<img
							src={image.url}
							alt={image.name}
							onError={() => setFailed(true)}
							onLoad={(event) => {
								const { naturalWidth } = event.currentTarget
								if (naturalWidth && room.current!.clientWidth / naturalWidth < 0.5) setFitted(false)
							}}
						/>
					</button>
				)}
			</div>
		</Window>
	)
}

export type TextViewerProps = {
	name: string
	size?: number
	// The page gets it: nothing while it is on the way.
	text?: string
	// The Inbox sends only the start of a long one: how much of it this is, in bytes.
	shown?: number
	failure?: string
	onClose: () => void
}

// A text file of the entry, over the page.
export function TextViewer({ name, size, text, shown, failure, onClose }: TextViewerProps) {
	const room = useRef<HTMLDivElement>(null)

	// A long file is read with the arrow keys, so the focus goes to it once it is here.
	useEffect(() => {
		if (text) room.current?.focus()
	}, [text])

	return (
		<Window name={name} info={size === undefined ? undefined : sizeInWords(size)} onClose={onClose}>
			<div ref={room} className={styles.room} tabIndex={0} role="region" aria-label={name} aria-busy={text === undefined && !failure}>
				{failure && <Notice tone="red">{failure}</Notice>}
				{shown !== undefined && size !== undefined && (
					<Notice tone="amber">
						Showing the first {sizeInWords(shown)} of {sizeInWords(size)}.
					</Notice>
				)}
				{!failure && <pre>{text ?? 'Loading…'}</pre>}
			</div>
		</Window>
	)
}
