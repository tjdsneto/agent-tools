import { useEffect, useEffectEvent, useState } from 'react'
import { placeAt } from './entry/address'
import { EntryPage } from './entry/EntryPage'

type Kept = { top?: number } | null

const here = () => placeAt(window.location)

// Where he was on a page, for when he comes back to it.
const keepTop = () => history.replaceState({ top: window.scrollY } satisfies Kept, '')

// The one part of the app that reads and changes the address.
export function App() {
	const [place, setPlace] = useState(here)
	const [top, setTop] = useState(() => (history.state as Kept)?.top ?? 0)

	function go(href: string, instead = false) {
		const url = new URL(href, window.location.href)
		const next = url.origin === window.location.origin ? placeAt(url) : null
		// Any other page is one the Inbox writes.
		if (!next || next.base !== place?.base) {
			window.location.assign(url)
			return
		}
		if (instead) history.replaceState(history.state, '', url)
		else {
			keepTop()
			history.pushState(null, '', url)
			setTop(0)
		}
		setPlace(next)
	}

	const followed = useEffectEvent((event: MouseEvent) => {
		if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
		const link = (event.target as Element).closest('a')
		if (!link || link.target || link.origin !== window.location.origin || placeAt(link)?.base !== place?.base) return
		event.preventDefault()
		go(link.href)
	})

	const returned = useEffectEvent(({ state }: PopStateEvent) => {
		setTop((state as Kept)?.top ?? 0)
		setPlace(here())
	})

	useEffect(() => {
		// An entry comes after its address, so the browser would put the page back before there is any.
		history.scrollRestoration = 'manual'
		const follow = (event: MouseEvent) => followed(event)
		const back = (event: PopStateEvent) => returned(event)
		document.addEventListener('click', follow)
		window.addEventListener('popstate', back)
		window.addEventListener('pagehide', keepTop)
		return () => {
			document.removeEventListener('click', follow)
			window.removeEventListener('popstate', back)
			window.removeEventListener('pagehide', keepTop)
		}
	}, [])

	return place && <EntryPage place={place} top={top} onGo={go} />
}
