import { useEffect, useEffectEvent } from 'react'
import type { Server } from './server'

// Calls back when anything in the Inbox changed. Changes come in bursts, as an answer that closes five
// questions, and each burst is one call.
export function useNews(server: Server, changed: () => void) {
	const tell = useEffectEvent(changed)

	useEffect(() => {
		let timer: ReturnType<typeof setTimeout> | undefined
		const stop = server.watch(() => {
			timer ??= setTimeout(() => {
				timer = undefined
				tell()
			}, 250)
		})
		return () => {
			clearTimeout(timer)
			stop()
		}
	}, [server])
}
