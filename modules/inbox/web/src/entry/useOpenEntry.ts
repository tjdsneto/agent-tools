import { useRef, useState } from 'react'
import type { Answer } from '../components/answer'
import type { FileLink } from '../components/Markdown'
import type { Rating } from '../components/Summary'
import type { EntryJson } from './json'
import { reasonOf, Refused, type Action, type Fields, type Server } from './server'

// What he can do on an entry, one thing at a time.
export type Doing = 'answer' | 'send-again' | 'dismiss' | 'more' | 'simpler' | 'follow-up' | 'improve' | 'improve-with' | 'review'

// The last thing he did: on its way, done, or not done and why.
export type Act = { is: Doing; answer?: Answer; done?: boolean; failure?: string }

export type Viewed = { is: 'image'; image: FileLink } | { is: 'text'; name: string; size?: number; text?: string; shown?: number; failure?: string }

export type DialogName = 'follow-up' | 'improve' | 'review'

type Open = {
	id: string
	// The newest the Inbox gave, and what the page shows of it.
	newest: EntryJson
	shown: EntryJson
	dialog: DialogName | null
	viewed: Viewed | null
	folded: boolean
	// He is in the middle of the agent's page, or of a clip.
	inFrame: boolean
	playing: boolean
	act: Act | null
	// His thumb, until the Inbox has it.
	rating?: Rating | null
	ratingFailure?: string
	// The answer was sent from here, and he stayed.
	justSent: boolean
}

const start = (entry: EntryJson): Open => ({
	id: entry.id, newest: entry, shown: entry, dialog: null, viewed: null, folded: true, inFrame: false, playing: false, act: null, justSent: false,
})

// Nobody has to be told that time passed, or what he just did: his thumb, and opening a report.
const old = ['ago', 'last_seen', 'summary_rating']
const said = (entry: EntryJson) => JSON.stringify(entry, (key, value) => (old.includes(key) ? undefined : value === 'unread' ? 'read' : value === 'Unread' ? 'Read' : value))

// What reaches the page while he is in the middle of something: what was said, what waits on the same
// thing, and the agent's page when he has not used it. The rest would move or change what he is reading.
function around({ shown, inFrame }: Open, { thread, blocker, related, frame }: EntryJson): EntryJson {
	return { ...shown, thread, blocker, related, frame: inFrame ? shown.frame : frame }
}

const verbs: Record<Doing, string> = {
	answer: 'It was not sent',
	'send-again': 'It was not sent',
	dismiss: 'It was not dismissed',
	more: 'It was not sent',
	simpler: 'It was not sent',
	'follow-up': 'It was not sent',
	improve: 'Improve did not start',
	'improve-with': 'It was not sent',
	review: 'A revisão não foi salva',
}

function failureOf(doing: Doing, error: unknown): string {
	const refused = error instanceof Refused
	if (doing === 'review') return `${verbs.review}: ${refused ? error.message : 'o Inbox não respondeu'}.${refused ? '' : ' Tente de novo.'}`
	return `${verbs[doing]}: ${reasonOf(error).replace(/\.$/, '')}.${refused ? '' : ' Try again.'}`
}

// The entry on the page, from the moment it opens: what he does with it, and how a newer one reaches the
// page. `typed`: he has written or picked something and not sent it.
export function useOpenEntry(newest: EntryJson | null, typed: boolean, server: Server, refresh: () => Promise<EntryJson | null>) {
	const [open, setOpen] = useState<Open | null>(newest && start(newest))
	const ratings = useRef<Promise<void>>(Promise.resolve())

	const busy = Boolean(open && (typed || open.inFrame || open.playing || !open.folded || open.dialog || open.viewed))
	if (newest && newest.id !== open?.id) setOpen(start(newest))
	else if (newest && open && newest !== open.newest) setOpen({ ...open, newest, shown: busy ? around(open, newest) : newest, act: open.act?.done ? null : open.act })

	// Only the entry it was meant for: by the time an answer comes he may be on the next one.
	const change = (id: string, next: (open: Open) => Partial<Open>) => setOpen((open) => (open?.id === id ? { ...open, ...next(open) } : open))
	const patch = (next: Partial<Open>) => open && change(open.id, () => next)

	// Puts the newest on the page, whatever he is in the middle of: he asked for it, or did it himself.
	const show = (entry: EntryJson, more: Partial<Open> = {}) => change(entry.id, () => ({ newest: entry, shown: entry, inFrame: false, playing: false, ...more }))

	// Sends what he did. The answer is the questions it closed, or null when it did not get there.
	async function send(doing: Doing, action: Action, fields: Fields = [], answer?: Answer): Promise<string[] | null> {
		if (!open || (open.act && !open.act.failure && !open.act.done)) return null
		const { id } = open
		change(id, () => ({ act: { is: doing, answer } }))
		try {
			const { answered = [] } = await server.post(id, action, fields)
			change(id, () => ({ act: { is: doing, answer, done: true } }))
			return answered
		} catch (error) {
			const failure = failureOf(doing, error)
			change(id, () => ({ act: { is: doing, failure } }))
			// It was refused for what the entry is by now, so the page must say what that is.
			if (error instanceof Refused && error.status === 409) {
				const entry = await refresh()
				if (entry) show(entry)
			}
			return null
		}
	}

	return {
		open,
		// A newer one waits for him.
		stale: Boolean(open && open.shown !== open.newest && said(open.shown) !== said(open.newest)),
		catchUp: () => open && show(open.newest, { folded: true }),
		patch,
		send,
		// What he did shows on the page he is on.
		async sendAndStay(doing: Doing, action: Action, fields?: Fields) {
			const done = await send(doing, action, fields)
			if (!done) return false
			const entry = await refresh()
			// With no newer page to show, at least the button is his again.
			if (entry) show(entry, { act: null, dialog: null, justSent: doing === 'send-again' })
			else if (open) change(open.id, () => ({ act: null, dialog: null }))
			return true
		},
		// The thumb moves at once. Presses are saved in the order they were made, and one that fails goes
		// back to what is saved.
		rate(rating: Rating | null) {
			if (!open) return
			const { id, shown } = open
			change(id, () => ({ rating, ratingFailure: undefined }))
			ratings.current = ratings.current.then(async () => {
				try {
					await server.post(id, 'rating', [['rating', rating ?? ''], ['mark', shown.summary_mark ?? '']])
					change(id, (now) => ({ shown: { ...now.shown, summary_rating: rating }, rating: now.rating === rating ? undefined : now.rating }))
				} catch (error) {
					change(id, () => ({ rating: undefined, ratingFailure: `Your rating was not saved. ${error instanceof Refused ? error.message : 'Try again.'}` }))
				}
			})
		},
		async view(file: FileLink) {
			if (!open) return
			const { id } = open
			const loading: Viewed = { is: 'text', name: file.name, size: file.size }
			change(id, () => ({ viewed: loading }))
			let viewed: Viewed
			try {
				const { text, size = file.size, cut } = await server.text(file.url)
				viewed = { ...loading, size, text, shown: cut ? new TextEncoder().encode(text).length : undefined }
			} catch (error) {
				viewed = { ...loading, failure: error instanceof Refused ? error.message : 'Could not load the file: the Inbox did not reply.' }
			}
			// He may have closed it, or opened another, by now.
			change(id, (now) => (now.viewed === loading ? { viewed } : {}))
		},
		// Opening a report marks it read.
		async markRead() {
			if (!open) return
			const { id } = open
			await server.post(id, 'read').then(
				() => change(id, ({ shown }) => ({ shown: { ...shown, state: 'read', state_text: 'Read' } })),
				// It stays unread, and is marked the next time it opens.
				() => {},
			)
		},
	}
}
