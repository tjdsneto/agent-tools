import { useCallback, useEffect, useRef, useState } from 'react'
import type { EntryJson } from './json'
import { reasonOf, Refused, type Server } from './server'

export type Problem = { is: 'missing' } | { is: 'failed'; why: string }

type Got = { asked: string; entry: EntryJson | null; problem: Problem | null }

// The entry an address is for, as the Inbox has it. While another one is on its way `entry` is still the
// last one, and `asked` says which address it is for. `refresh` asks again, and gives what came.
export function useEntry(id: string, server: Server) {
	const [got, setGot] = useState<Got>({ asked: '', entry: null, problem: null })
	const [trying, setTrying] = useState(false)
	const turn = useRef(0)
	const last = useRef<{ id: string; coming: Promise<EntryJson | null> }>(null)

	const refresh = useCallback((): Promise<EntryJson | null> => {
		const mine = ++turn.current
		const coming = ask()
		last.current = { id, coming }
		return coming

		async function ask() {
			let next: Got
			try {
				next = { asked: id, entry: await server.entry(id), problem: null }
			} catch (error) {
				next = { asked: id, entry: null, problem: error instanceof Refused && error.status === 404 ? { is: 'missing' } : { is: 'failed', why: reasonOf(error) } }
			}
			// Only the last question counts: an answer that comes late is an old one. Whoever waits for this
			// one gets the newer.
			if (mine !== turn.current) return last.current?.id === id ? last.current.coming : null
			// What is on the page stays when the Inbox is away for a moment.
			setGot((old) => (next.problem?.is === 'failed' && old.asked === id && old.entry ? old : next))
			return next.entry
		}
	}, [id, server])

	useEffect(() => {
		void refresh()
	}, [refresh])

	async function retry() {
		setTrying(true)
		await refresh()
		setTrying(false)
	}

	return { ...got, refresh, retry, trying }
}
