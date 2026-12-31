import { useState, useSyncExternalStore } from 'react'
import { between, paneWidth } from '../components/pane'

// The same width the bar goes back to one row at (TopBar.module.css).
const wide = window.matchMedia('(min-width: 1100px)')

function onWide(changed: () => void) {
	wide.addEventListener('change', changed)
	return () => wide.removeEventListener('change', changed)
}

// A browser can refuse to keep anything; the page works without.
function read(key: string): string | null {
	try {
		return localStorage.getItem(key)
	} catch {
		return null
	}
}

function keep(key: string, value: string) {
	try {
		localStorage.setItem(key, value)
	} catch {
		// It is as wide as usual on the next visit.
	}
}

// The list beside the entry. On a wide screen it is a column, open until he closes it, and that is
// remembered. On a narrow one it is a drawer over the entry, closed until he opens it, and closed again
// on the next entry.
export function usePane(id: string) {
	const isWide = useSyncExternalStore(onWide, () => wide.matches)
	const [column, setColumn] = useState(() => read('inbox-pane') !== 'collapsed')
	// The entry the drawer was opened over.
	const [drawer, setDrawer] = useState<string | null>(null)
	const [width, setWidth] = useState(() => between(Number.parseInt(read('inbox-pane-w') ?? '', 10) || paneWidth.usual))

	// A drawer left open does not come back when the screen is narrow again.
	if (isWide && drawer) setDrawer(null)

	return {
		as: isWide ? ('column' as const) : ('drawer' as const),
		open: isWide ? column : drawer === id,
		width,
		toggle() {
			if (!isWide) return setDrawer(drawer === id ? null : id)
			setColumn(!column)
			keep('inbox-pane', column ? 'collapsed' : 'open')
		},
		closeDrawer: () => setDrawer(null),
		resize(next: number) {
			setWidth(next)
			keep('inbox-pane-w', String(next))
		},
	}
}
