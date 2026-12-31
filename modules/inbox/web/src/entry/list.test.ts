import { describe, expect, it } from 'vitest'
import type { EntryJson, RowJson } from './json'
import { kept, nextOf, rowsOf, withOpen } from './list'

const row = (id: string, more: Partial<RowJson> = {}) => ({ id, kind: 'ask', title: id, state: 'open', blocker: null, project: { initials: id }, ...more }) as RowJson
const rows = (...ids: string[]) => ids.map((id) => row(id))
const ids = (list: RowJson[]) => list.map(({ id }) => id).join(' ')
const shared = row('b', { blocker: { key: 'k', questions: ['b', 'x', 'y'].map((id) => ({ id, title: id, item: id })) } })

describe('rowsOf', () => {
	it('puts the parts of a divided list one after the other', () => {
		const part = (list: RowJson[], sections: object[] = []) => ({ title: null, rows: list, sections })
		expect(ids(rowsOf({ sections: [part(rows('a'), [part(rows('b', 'c'))]), part(rows('d'))] } as never))).toBe('a b c d')
	})

	it('is empty for a view with no entries, as the runs', () => expect(rowsOf({} as never)).toEqual([]))
})

describe('kept', () => {
	it('puts the open entry back where it was', () => {
		expect(ids(kept(rows('a', 'c', 'd'), rows('a', 'b', 'c'), ['b']))).toBe('a b c d')
		expect(ids(kept(rows('b', 'c'), rows('a', 'b', 'c'), ['a']))).toBe('a b c')
	})

	it('goes after the nearest row before it that is still there', () => expect(ids(kept(rows('a', 'd'), rows('a', 'b', 'c', 'd'), ['c']))).toBe('a c d'))

	it('keeps the open entry and the row with the focus', () => expect(ids(kept(rows('a', 'e'), rows('a', 'b', 'c', 'e'), ['b', 'c']))).toBe('a b c e'))

	it('adds nothing twice, and nothing it never had', () => {
		expect(ids(kept(rows('a', 'b'), rows('a', 'b'), ['b', 'z', null]))).toBe('a b')
		expect(ids(kept([row('a'), shared], [row('a'), row('x')], ['x']))).toBe('a b')
	})
})

describe('withOpen', () => {
	const entry = (id: string, more: Partial<EntryJson> = {}) => ({ id, kind: 'post', title: id, state: 'read', control: null, answer: null, project: { initials: 'E' }, ...more }) as EntryJson

	it('puts an entry the list does not have on top', () => expect(ids(withOpen(rows('a', 'b'), entry('z')))).toBe('z a b'))

	it('takes the state from the entry and the letters from the list', () => {
		const [open] = withOpen([row('a', { kind: 'post', state: 'unread' })], entry('a'))
		expect(open).toMatchObject({ state: 'read', project: { initials: 'a' } })
	})

	it('leaves the row of a shared blocker as it is when the open one is not its first', () => expect(withOpen([shared], entry('x'))).toEqual([shared]))
})

describe('nextOf', () => {
	it('is the row after this one', () => expect(nextOf(rows('a', 'b', 'c'), 'b', false)).toEqual({ id: 'c' }))

	it('skips the questions one answer closed', () => {
		expect(nextOf([shared, row('c')], 'y', false)).toEqual({ id: 'c' })
		expect(nextOf(rows('a', 'b', 'c'), 'a', false, ['a', 'b'])).toEqual({ id: 'c' })
	})

	it('knows an end from a list that goes on', () => {
		expect(nextOf(rows('a', 'b'), 'b', false)).toBe('end')
		expect(nextOf(rows('a', 'b'), 'b', true)).toBeUndefined()
	})

	it('is not known for an entry that is nowhere', () => expect(nextOf(rows('a'), 'z', false)).toBeUndefined())
})
