import { useEffect, useRef, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import { between, paneWidth } from './pane'
import styles from './SideList.module.css'

export type SideListProps = {
	// A column beside the entry, or a drawer over it where there is no room for one.
	as: 'column' | 'drawer'
	// The entry that is open: its row is brought into sight.
	current: string
	width: number
	onWidthChange: (width: number) => void
	// Only a drawer closes from here.
	onClose: () => void
	// The rows, or why there are none.
	children: ReactNode
}

// The list the entry came from. It is on the screen while it is drawn.
export function SideList({ as, current, width, onWidthChange, onClose, children }: SideListProps) {
	const pane = useRef<HTMLElement>(null)
	const drawer = as === 'drawer'

	// Once for each entry, as soon as its row is here: the rows can come after the list. Only the list
	// scrolls to it, never the page.
	const seen = useRef('')
	useEffect(() => {
		const box = pane.current!
		const row = seen.current !== current && box.querySelector('[aria-current="page"]')?.closest('li')
		if (!row) return
		seen.current = current
		const { top, bottom } = row.getBoundingClientRect()
		const room = box.getBoundingClientRect()
		if (top < room.top) box.scrollTop += top - room.top
		else if (bottom > room.bottom) box.scrollTop += bottom - room.bottom
	})

	// A drawer takes the focus while it is open, and gives it back.
	useEffect(() => {
		if (!drawer) return
		const before = document.activeElement
		const box = pane.current!
		const first = box.querySelector<HTMLElement>('[aria-current="page"]') ?? box
		first.focus({ preventScroll: true })
		return () => {
			if (before instanceof HTMLElement && before.isConnected && (box.contains(document.activeElement) || document.activeElement === document.body)) before.focus()
		}
	}, [drawer])

	function drag(event: PointerEvent<HTMLDivElement>) {
		if (event.currentTarget.hasPointerCapture(event.pointerId)) onWidthChange(between(event.clientX - pane.current!.getBoundingClientRect().left))
	}

	function step(event: KeyboardEvent) {
		const next = { ArrowLeft: width - 20, ArrowRight: width + 20, Home: paneWidth.min, End: paneWidth.max }[event.key]
		if (next === undefined) return
		event.preventDefault()
		onWidthChange(between(next))
	}

	return (
		<div
			className={styles[as]}
			style={drawer ? undefined : { width }}
			onKeyDown={(event) => {
				if (event.key !== 'Escape' || !drawer) return
				event.stopPropagation()
				onClose()
			}}
			// The entry he picks may be the one under the drawer.
			onClick={(event) => {
				if (drawer && (event.target as Element).closest('[aria-current="page"]')) onClose()
			}}
		>
			{drawer && <div className={styles.scrim} onClick={onClose} />}
			<nav ref={pane} className={styles.pane} aria-label="Inbox entries" tabIndex={-1}>
				{children}
			</nav>
			{!drawer && (
				<div
					className={styles.edge}
					role="separator"
					tabIndex={0}
					aria-orientation="vertical"
					aria-label="Resize list"
					aria-valuemin={paneWidth.min}
					aria-valuemax={paneWidth.max}
					aria-valuenow={width}
					title="Drag to resize. Double-click for the usual width."
					onPointerDown={(event) => {
						event.preventDefault()
						event.currentTarget.setPointerCapture(event.pointerId)
					}}
					onPointerMove={drag}
					onDoubleClick={() => onWidthChange(paneWidth.usual)}
					onKeyDown={step}
				/>
			)}
		</div>
	)
}

// In place of the rows: nothing in this view, or it did not load.
export function SideNote({ children }: { children: ReactNode }) {
	return <div className={styles.note}>{children}</div>
}

// Rows on their way.
export function SideLoading() {
	return (
		<div className={styles.loading} role="status">
			<span className="sr-only">Loading the list…</span>
			{[1, 2, 3, 4, 5].map((row) => (
				<div key={row}>
					<i />
					<i />
					<i />
				</div>
			))}
		</div>
	)
}
