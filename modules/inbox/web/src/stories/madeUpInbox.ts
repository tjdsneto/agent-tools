import { fn } from 'storybook/test'
import type { EntryJson, FeedJson, RowJson, SessionJson, When } from '../entry/json'
import { Refused, type Server } from '../entry/server'
import { importOptions } from './madeUp'
import { agentPage, context, detail, digest, picture, summary } from './madeUpEntry'

// The Inbox as its page asks for it: the same invented questions, in the words of the JSON.

const when = (at: string, text: string, ago: string): When => ({ at, text, hour: at.slice(11, 16), ago })
const monday = when('2026-12-14T09:12:00-03:00', 'Dec 14', '16 d ago')
const today = when('2026-12-30T08:15:00-03:00', '08:15', '20 min ago')

const weather = { name: 'weather-app', initials: 'W', picture: null, emoji: null, colour: null }
const bookshop = { name: 'bookshop', initials: 'B', picture: null, emoji: null, colour: null }

const session: SessionJson = {
	id: 'made-up-1', engine: 'claude', attended: false, agent: 'shipper', item: '0140', script: null, run: '20261230-shipper', state: 'live',
	url: 'http://127.0.0.1:8765/session/made-up-1', title: 'Nightly import fixes', project: 'weather-app', last_seen: today,
}

export const question: EntryJson = {
	id: 'wx-q31', kind: 'ask', class: null, title: 'How should the nightly import handle rows it has already stored?', priority: 'normal', state: 'open', state_text: null,
	created: monday, project: weather, source_text: null, links: [{ url: 'https://example.com/0140', label: 'weather-app · 0140', note: 'Make the nightly import finish' }],
	session, working_on: 'Make the nightly import finish', topic_path: [], trouble: null,
	can: { answer: true, follow_up: true, improve: true, dismiss: true }, follow_up_agent: null,
	summary_html: summary, summary_rating: null, summary_mark: 'a1', digest_html: null, fold: { label: 'Remember the context', context_html: context, detail_html: detail },
	frame: null, files: [], control: { type: 'choice', options: importOptions, long: false, revise: null }, blocker: null, answer: null, thread: [], followup_held: false,
	change: null, improve: null, review: null, related: { label: 'On this issue', entries: [] },
}

export const report: EntryJson = {
	...question, id: 'wx-r52', kind: 'post', title: 'The nightly import ran: 1,204 new readings, none skipped', priority: 'low', state: 'unread', state_text: 'Unread', created: today, links: [],
	session: { ...session, agent: null, item: null, engine: null, id: null, url: null, script: 'nightly-import', title: null }, working_on: null,
	topic_path: [{ id: 'tp-1', title: 'Make the nightly import finish', kind: 'intent' }, { id: 'tp-2', title: 'First night', kind: null }],
	can: { answer: false, follow_up: true, improve: true, dismiss: true }, summary_html: '<p>All 14 stations are in. The charts are up to date again.</p>', control: null,
	fold: { label: 'Full report', context_html: context, detail_html: detail }, related: { label: 'On this topic', entries: [{ id: 'wx-q31', title: question.title, state: 'open', state_text: null, created: monday }] },
}

const answer: NonNullable<EntryJson['answer']> = { value: 'skip', words: ['Skip the rows it already has'], comment: 'Say how many in the log.', comments: [], from: 'the web', sent: today, delivery: { is: 'failed' } }

export const undelivered: EntryJson = {
	...question, state: 'undelivered', state_text: 'Not delivered', answer, trouble: { is: 'not-delivered', until: null }, can: { answer: true, follow_up: true, improve: false, dismiss: true },
}

export const delivered: EntryJson = { ...undelivered, state: 'delivered', state_text: 'Answered', trouble: null, answer: { ...answer, delivery: { is: 'delivered', resumed: true } }, can: { ...undelivered.can, answer: false, dismiss: false } }

export const held: EntryJson = { ...question, trouble: { is: 'held', until: '14:10' } }

export const unreachable: EntryJson = { ...question, trouble: { is: 'unanswerable', until: null } }

export const withPictures: EntryJson = {
	...question, digest_html: digest,
	files: [
		{ name: 'three-nights.png', kind: 'image', size: 48213, url: picture(600, 700), provider: null },
		{ name: 'import.log', kind: 'text', size: 20480, url: '#log', provider: null },
	],
}

export const withPage: EntryJson = {
	...question, frame: { src: agentPage, sandbox: 'allow-scripts', choices: ['skip', 'drop'], images: { 'readings.png': { url: picture(), size: 48213 } }, files: [] },
}

export const change: EntryJson = {
	...question, title: 'Approve the import that skips the rows it has?', control: { type: 'approve', options: [], long: false, revise: 'Request changes' }, fold: null,
	change: {
		item: { id: '0140', title: 'Make the nightly import finish', url: 'https://example.com/0140', filed: '2026-12-12' }, branch: 'tn/fix/0140-nightly-import', target: 'main',
		worktree: { path: '/projects/weather-app-wt/0140-nightly-import', open_url: 'cursor://file/projects/weather-app-wt/0140-nightly-import', editor: 'Cursor' }, gone: null,
		size: { commits: 3, files: 5, added: 84, removed: 12 }, drafts: [{ id: 'c1', label: 'import.py:40–42', text: 'Log how many were skipped here.', commit: null, whole: true }],
	},
}

export const sharedBlocker: EntryJson = {
	...question, blocker: { key: 'weather-app:disk-full', questions: ['0140', '0141', '0143'].map((item, index) => ({ id: `wx-q3${index + 1}`, title: question.title, item })) },
}

const row = ({ id, kind, title, priority, state, state_text, created, project, session, trouble, blocker }: EntryJson, more: Partial<RowJson> = {}): RowJson => ({
	id, kind, title, priority, state, state_text, created, project, session, trouble, blocker, suggested: null, answer: null, ...more,
})

export const after: EntryJson = { ...question, id: 'bk-q20', title: 'Should the search page show books that are out of print?', project: bookshop, links: [], fold: null, summary_html: '<p>The search page shows only what is in stock.</p>' }

export const rows = (open: EntryJson) => [
	row({ ...question, id: 'wx-q40', title: 'Rename the stations?', created: today }),
	row(open, open.kind === 'ask' ? { suggested: 'Skip the rows it already has' } : {}),
	row(after, { suggested: 'Show them, marked' }),
]

export function feed(rows: RowJson[], kind: 'to-answer' | 'updates' = 'to-answer'): FeedJson {
	return {
		view: { name: kind, project: null, sort: 'needs' }, counts: { to_answer: 7, updates: 12 },
		projects: [{ key: 'weather', name: 'weather-app', registered: true }, { key: 'books', name: 'bookshop', registered: true }],
		intents: [{ id: 'tp-1', title: 'Make the nightly import finish' }], sections: [{ title: null, rows, sections: [] }], next: null,
	}
}

// What a story asks for, and does not get.
export const never = () => new Promise<never>(() => {})

export type MadeUpInbox = Server & {
	// The entry as the Inbox has it from now on, and word of it to the page. Null: it is gone.
	becomes: (entry: EntryJson | null) => void
}

// An Inbox that holds one entry in its list, and `after`, which follows it.
export function madeUpInbox(open: EntryJson, more: Partial<Server> = {}): MadeUpInbox {
	let now: EntryJson | null = open
	let tell = (_id: string | null) => {}
	return {
		entry: fn(async (id) => {
			const entry = id === after.id ? after : now
			if (!entry) throw new Refused(404, 'no such entry')
			return entry
		}),
		feed: fn(async () => feed(rows(now ?? open), open.kind === 'ask' ? 'to-answer' : 'updates')),
		post: fn(async (id) => ({ answered: [id] })),
		text: fn(async () => ({ text: 'Friday: stopped at row 812 of 1,204\nSaturday: stopped at row 3\n', size: 66, cut: false })),
		remember: fn(async () => {}),
		watch: (changed) => {
			tell = changed
			return () => {}
		},
		...more,
		becomes: (entry) => {
			now = entry
			tell(open.id)
		},
	}
}
