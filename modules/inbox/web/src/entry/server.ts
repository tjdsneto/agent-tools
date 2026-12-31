import { queryOf, type View } from './address'
import type { EntryJson, FeedJson } from './json'

// The Inbox said no, and why.
export class Refused extends Error {
	status: number
	constructor(status: number, message: string) {
		super(message)
		this.status = status
	}
}

export type Action = 'answer' | 'dismiss' | 'followup' | 'improve' | 'review' | 'rating' | 'read'
export type Fields = [name: string, value: string][]

export type TextFile = { text: string; size?: number; cut: boolean }

// Everything the page asks of the Inbox. The stories bring one of their own.
export type Server = {
	entry: (id: string) => Promise<EntryJson>
	// `reach`: entries the list must get to, the first that is in it.
	feed: (view: View, reach: string[]) => Promise<FeedJson>
	post: (id: string, action: Action, fields?: Fields) => Promise<{ answered?: string[] }>
	text: (url: string) => Promise<TextFile>
	// Keeps a pick for every page and visit after this one. `project` null is all of them.
	remember: (id: string, pick: { project?: string | null; sort?: string }) => Promise<void>
	// Says which entry changed, or null when it cannot tell. The answer stops it.
	watch: (changed: (id: string | null) => void) => () => void
}

async function ask<Answer>(url: string, init?: RequestInit): Promise<Answer> {
	const response = await fetch(url, { ...init, headers: { Accept: 'application/json' } })
	const body = await response.json().catch(() => null)
	if (!response.ok) throw new Refused(response.status, body?.error ?? `the Inbox answered ${response.status}`)
	return body as Answer
}

const at = (id: string) => encodeURIComponent(id)

export const inbox: Server = {
	entry: (id) => ask(`/api/e/${at(id)}`),
	feed: (view, reach) => {
		const query = new URLSearchParams(queryOf(view))
		// Beside an entry the list is one list.
		query.set('group', 'none')
		for (const id of reach) query.append('at', id)
		return ask(`/api/feed?${query}`)
	},
	post: (id, action, fields = []) => ask(`/e/${at(id)}/${action}`, { method: 'POST', body: new URLSearchParams(fields) }),
	text: async (url) => {
		const response = await fetch(url)
		if (!response.ok) throw new Refused(response.status, `Could not load the file (${response.status}).`)
		const size = Number.parseInt(response.headers.get('X-Artifact-Size') ?? '', 10)
		return { text: await response.text(), size: Number.isFinite(size) ? size : undefined, cut: response.headers.get('X-Artifact-Truncated') === '1' }
	},
	// The page's own address keeps a pick in a cookie, so the lists the Inbox writes have it too.
	remember: async (id, { project, sort }) => {
		const query = new URLSearchParams()
		if (project !== undefined) query.set('project', project ?? 'all')
		if (sort) query.set('sort', sort)
		await fetch(`/next/e/${at(id)}?${query}`)
	},
	watch: (changed) => {
		let stream: EventSource | null = null
		const listen = () => {
			// The first message only says it is listening.
			let started = false
			stream = new EventSource('/events')
			stream.onmessage = ({ data }) => {
				if (started) changed(data === 'refresh' ? null : data)
				started = true
			}
		}
		const stop = () => stream?.close()
		// A page kept by the browser for Back has missed what happened meanwhile.
		const back = ({ persisted }: PageTransitionEvent) => {
			if (!persisted) return
			listen()
			changed(null)
		}
		listen()
		window.addEventListener('pagehide', stop)
		window.addEventListener('pageshow', back)
		return () => {
			stop()
			window.removeEventListener('pagehide', stop)
			window.removeEventListener('pageshow', back)
		}
	},
}

// Why something did not work, in the words of whoever knows.
export function reasonOf(error: unknown): string {
	return error instanceof Refused ? error.message : 'the Inbox did not reply'
}

export const sentence = (reason: string) => `${reason[0].toUpperCase()}${reason.slice(1).replace(/\.$/, '')}.`
