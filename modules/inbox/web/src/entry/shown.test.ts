import { describe, expect, it } from 'vitest'
import { linksFrom } from './address'
import type { EntryJson, SessionJson } from './json'
import { answeredOf, askerOf, filtersOf, headerOf, narrowedBy, relatedOf, tabsOf, touched } from './shown'

const links = linksFrom({ base: '/e/', id: 'wx-q31', view: {} })
const session: SessionJson = { id: 's', engine: 'claude', attended: null, agent: null, item: null, script: null, run: null, state: 'live', url: 'http://board/s', title: 'Import fixes', project: null, last_seen: null }
const entry = (more: Partial<EntryJson>) =>
	({ id: 'wx-q31', kind: 'ask', state: 'open', priority: 'normal', title: 'Which?', created: {}, project: {}, session: null, control: null, answer: null, ...more }) as EntryJson

describe('askerOf', () => {
	it('names an agent and its task, or a script', () => {
		expect(askerOf({ ...session, agent: 'shipper', item: '0140' }).name).toBe('shipper on 0140')
		expect(askerOf({ ...session, script: 'nightly' }).name).toBe('nightly')
	})

	it('calls only a run the autopilot', () => {
		const mode = (attended: boolean | null, run: string | null) => askerOf({ ...session, attended, run }).session?.mode
		expect([mode(false, '20261231-shipper'), mode(false, null), mode(true, null), mode(null, null)]).toEqual(['autopilot', 'unattended', 'attended', undefined])
	})

	it('says nothing of a mode nobody knows, and puts the rest in the chip', () => {
		const { name, session: chip } = askerOf(session, 'Ship it')
		expect(name).toBeUndefined()
		expect(chip).toEqual({ mode: undefined, harness: 'claude', href: 'http://board/s', details: ['Import fixes', 'Working on: Ship it'] })
	})
})

describe('headerOf', () => {
	const face = { name: 'weather', initials: 'W', emoji: null, picture: null, colour: null }

	it('says a priority only when it is not the ordinary one', () => {
		const said = (kind: 'ask' | 'post', priority: 'urgent' | 'normal' | 'low') => headerOf(entry({ kind, priority }), face).priority
		expect([said('ask', 'normal'), said('ask', 'low'), said('post', 'low'), said('post', 'urgent')]).toEqual([undefined, 'low', undefined, 'urgent'])
	})

	it('says that it ended only when nobody answered', () => {
		expect(headerOf(entry({ state: 'withdrawn', state_text: 'Withdrawn' }), face).ended).toBe('Withdrawn')
		expect(headerOf(entry({ state: 'delivered', state_text: 'Answered' }), face).ended).toBeUndefined()
	})

	it('falls back on the session’s own name', () => expect(headerOf(entry({ session }), face).asker).toBe('Import fixes'))
})

it('shows an answer in the words of its options', () => {
	const answer = { value: 'other', words: ['Other'], comment: 'Ask me on Monday.', comments: [], from: 'the web', sent: null, delivery: { is: 'failed' } as const }
	const control = { type: 'choice', options: [{ id: 'a', label: 'Alpha' }], long: false, revise: null } as const
	expect(answeredOf(entry({ control, answer } as never), links)).toMatchObject({ lines: ['Ask me on Monday.'], comment: null })
	expect(answeredOf(entry({ control, answer: { ...answer, value: 'a' } } as never), links)).toMatchObject({ lines: ['Alpha'], comment: 'Ask me on Monday.' })
	expect(answeredOf(entry({}), links)).toBeNull()
})

it('says where a related entry stands, and nothing of an open one', () => {
	const [open, held, late] = relatedOf(
		[{ state: 'open', state_text: null }, { state: 'open', state_text: 'Held' }, { state: 'expired', state_text: 'Expired' }].map((one) => ({ id: 'x', title: 'x', created: {}, ...one })) as never,
		links,
	)
	expect([open.state, held.state, late.state]).toEqual([undefined, { text: 'Held', tone: 'amber' }, { text: 'Expired', tone: 'grey' }])
})

it('knows a draft he wrote from the one the form starts with', () => {
	const start = { picks: ['a'], words: '' }
	expect([undefined, start, { picks: ['b'], words: '' }, { picks: ['a'], words: 'x' }].map((draft) => touched(draft, start))).toEqual([false, false, true, true])
})

describe('the bar', () => {
	it('counts what waits in the two lists that have something waiting', () => {
		expect(tabsOf({ kind: 'post' }, links, { to_answer: 1, updates: 3 })).toMatchObject([
			{ label: 'To answer', count: 1, of: 'question', current: false },
			{ label: 'Updates', count: 3, of: 'unread', current: true },
			{ label: 'Runs', current: false },
			{ label: 'Done', current: false },
		])
	})

	it('counts only the filters that narrow the list further than the list does', () => {
		expect([{}, { kind: 'ask', state: 'open' }, { kind: 'post' }, { state: 'expired', engine: 'codex' }, { history: '1', kind: 'ask' }, { kind: 'post', state: 'open' }].map(narrowedBy)).toEqual([0, 0, 0, 2, 1, 1])
	})

	it('offers an intent that is on and has no entry left, and none when there is none', () => {
		expect(filtersOf({ intent: 'tp-1' }, 'needs').find(({ key }) => key === 'intent')?.options.map(({ value }) => value)).toEqual(['', 'tp-1'])
		expect(filtersOf({}, 'needs').map(({ key }) => key)).toEqual(['kind', 'engine', 'state', 'sort'])
	})
})
