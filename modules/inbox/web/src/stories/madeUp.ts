import type { Control, Option } from '../components/answer'
import type { FeedRowProps } from '../components/FeedRow'

// Every entry in the stories is invented: this repository is public, and the real questions are not.

const weather = { name: 'weather-app', initials: 'W' }
const bookshop = { name: 'bookshop', initials: 'B' }
const board = 'http://127.0.0.1:8765/session/'

export const nightlyImport: FeedRowProps = {
	id: 'wx-q31',
	kind: 'question',
	title: 'How should the nightly import handle rows it has already stored?',
	href: '#wx-q31',
	project: weather,
	item: '0140',
	session: { name: 'shipper', mode: 'autopilot', harness: 'claude', href: `${board}made-up-1` },
	when: 'Dec 14',
	at: '2026-12-14T09:12:00-03:00',
	suggested: 'Skip the rows it already has',
}

export const outOfPrint: FeedRowProps = {
	id: 'bk-q20',
	kind: 'question',
	title: 'Should the search page show books that are out of print?',
	href: '#bk-q20',
	project: bookshop,
	item: '0011',
	session: { name: 'worker', mode: 'autopilot', harness: 'agy', href: `${board}made-up-2` },
	when: 'Dec 17',
	at: '2026-12-17T14:40:00-03:00',
	suggested: 'Show them, marked',
}

export const followUps: FeedRowProps = {
	id: 'bk-q14',
	kind: 'question',
	title: 'Open the two follow-up tasks from the catalogue audit?',
	href: '#bk-q14',
	project: bookshop,
	session: { mode: 'attended', harness: 'cursor', href: `${board}made-up-3` },
	when: 'Dec 6',
	at: '2026-12-06T18:05:00-03:00',
	suggested: 'Open both',
}

export const paperSupplier: FeedRowProps = {
	id: 'bk-q12',
	kind: 'question',
	title: 'Which paper supplier should the spring reprint use?',
	href: '#bk-q12',
	project: bookshop,
	session: { harness: 'cursor', href: `${board}made-up-4` },
	when: 'Dec 6',
	at: '2026-12-06T11:30:00-03:00',
	suggested: 'Northern Mills',
	trouble: { is: 'unanswerable' },
}

export const stationNames: FeedRowProps = {
	id: 'wx-q40',
	kind: 'question',
	title: 'Rename the stations?',
	href: '#wx-q40',
	project: weather,
	session: { mode: 'attended', harness: 'claude', href: `${board}made-up-5` },
	when: '08:15',
	at: '2026-12-30T08:15:00-03:00',
}

export const queueOrder: FeedRowProps = {
	id: 'wx-q25',
	kind: 'question',
	title: 'Which readings go first when the queue is full?',
	href: '#wx-q25',
	project: weather,
	session: { mode: 'attended', harness: 'cursor', href: `${board}made-up-6` },
	when: 'Dec 1',
	at: '2026-12-01T16:20:00-03:00',
	answer: 'The newest first',
	trouble: { is: 'not-delivered' },
}

export const importReport: FeedRowProps = {
	id: 'wx-r52',
	kind: 'report',
	title: 'The nightly import ran: 1,204 new readings, none skipped',
	href: '#wx-r52',
	project: weather,
	session: { name: 'nightly-import', mode: 'unattended' },
	when: '06:02',
	at: '2026-12-30T06:02:00-03:00',
	unread: true,
}

export const toAnswer = [stationNames, outOfPrint, nightlyImport, followUps, queueOrder, paperSupplier]

export const importOptions: Option[] = [
	{ id: 'wait', label: 'Wait until the old import has finished' },
	{ id: 'drop', label: 'Drop the old rows', description: 'Faster, but last month’s report loses its totals.' },
	{ id: 'skip', label: 'Skip the rows it already has', description: 'The import keeps running and the old rows stay readable.', recommended: true },
]

export const choice: Control = { type: 'choice', options: importOptions }

export const stationsToMove: Control = {
	type: 'multi',
	options: [
		{ id: 'north', label: 'North harbour', description: 'Reports every ten minutes. Its battery is new.', recommended: true },
		{ id: 'hill', label: 'Windmill hill' },
		{ id: 'lake', label: 'Lake shore', description: 'Has not reported since Friday.' },
		{ id: 'old', label: 'Old railway bridge' },
	],
}
