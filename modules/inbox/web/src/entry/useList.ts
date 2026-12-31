import { useCallback, useEffect, useRef, useState } from 'react'
import { queryOf, type View } from './address'
import type { FeedJson, RowJson } from './json'
import { kept, nextOf, rowsOf } from './list'
import type { Server } from './server'

type Got = { list: string; feed: FeedJson; rows: RowJson[] }

// The list the entry was opened from. `held` gives the id of the row the keyboard is on.
export function useList(view: View, id: string, server: Server, held: (rows: RowJson[]) => string | null) {
	const [got, setGot] = useState<Got | null>(null)
	const [failed, setFailed] = useState(false)
	const turn = useRef(0)
	const list = queryOf(view)
	const here = useRef({ got, id, held })
	useEffect(() => {
		here.current = { got, id, held }
	})

	// `fresh`: it is another list now, so nothing in it keeps its place.
	const ask = useCallback(
		async (fresh = false): Promise<RowJson[] | null> => {
			const mine = ++turn.current
			const { got, id } = here.current
			const before = !fresh && got?.list === list ? got.rows : []
			const next = nextOf(before, id, false)
			const feed = await server.feed(Object.fromEntries(new URLSearchParams(list)), next && next !== 'end' ? [id, next.id] : [id]).catch(() => null)
			const came = feed && rowsOf(feed)
			if (mine !== turn.current) return came
			setFailed(!feed)
			if (!feed || !came) return null
			const { id: open, held } = here.current
			setGot({ list, feed, rows: kept(came, before, [open, held(before)]) })
			return came
		},
		[list, server],
	)
	const asked = useRef<Promise<RowJson[] | null>>(Promise.resolve(null))
	const refresh = useCallback((fresh?: boolean) => (asked.current = ask(fresh)), [ask])

	useEffect(() => {
		void refresh()
	}, [refresh])

	// Another list's rows are not this one's. What is said about the whole Inbox still holds.
	const rows = got?.list === list ? got.rows : null
	// `coming`: the rows, once they are here.
	return { feed: got?.feed ?? null, rows, failed, refresh, coming: () => asked.current }
}
