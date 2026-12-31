import { useCallback, useEffect, useRef, useState } from 'react'
import { queryOf, type View } from './address'
import type { FeedJson, RowJson } from './json'
import { holds, kept, nextOf, rowsOf } from './list'
import type { Server } from './server'

type Got = { list: string; feed: FeedJson; rows: RowJson[]; reached: Set<string> }
type Failed = { list: string; id: string }

// The list the entry was opened from. `held` gives the id of the row the keyboard is on.
export function useList(view: View, id: string, server: Server, held: (rows: RowJson[]) => string | null) {
	const [got, setGot] = useState<Got | null>(null)
	const [failed, setFailed] = useState<Failed | null>(null)
	const turn = useRef(0)
	const inFlight = useRef('')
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
			inFlight.current = `${list}\0${id}`
			const before = !fresh && got?.list === list ? got.rows : []
			const next = nextOf(before, id, false)
			const feed = await server.feed(Object.fromEntries(new URLSearchParams(list)), next && next !== 'end' ? [id, next.id] : [id]).catch(() => null)
			const came = feed && rowsOf(feed)
			if (mine !== turn.current) return came
			inFlight.current = ''
			setFailed(feed ? null : { list, id })
			if (!feed || !came) return null
			const { id: open, held } = here.current
			setGot({ list, feed, rows: kept(came, before, [open, held(before)]), reached: new Set([id]) })
			return came
		},
		[list, server],
	)
	const asked = useRef<Promise<RowJson[] | null>>(Promise.resolve(null))
	const refresh = useCallback((fresh?: boolean) => (asked.current = ask(fresh)), [ask])

	const placed = Boolean(
		got?.list === list &&
			(got.reached.has(id) || (got.rows.some((row) => holds(row, id)) && nextOf(got.rows, id, Boolean(got.feed.next)) !== undefined)),
	)
	const failedFor = failed?.list === list && failed.id === id

	useEffect(() => {
		if (placed || failedFor || inFlight.current === `${list}\0${id}`) return
		void refresh()
	}, [placed, failedFor, list, id, refresh])

	// Another list's rows are not this one's. What is said about the whole Inbox still holds.
	const rows = got?.list === list ? got.rows : null
	// `settled`: the list has placed this entry (or failed trying), so a report can safely be marked read.
	return { feed: got?.feed ?? null, rows, failed: failedFor, settled: placed || failedFor, refresh, coming: () => asked.current }
}
