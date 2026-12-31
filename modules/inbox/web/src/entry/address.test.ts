import { describe, expect, it } from 'vitest'
import { linksFrom, listOf, placeAt } from './address'

const at = (path: string) => {
	const { pathname, search } = new URL(path, 'http://inbox')
	return placeAt({ pathname, search })
}

describe('placeAt', () => {
	it('reads the entry and the list it was opened from', () => {
		expect(at('/next/e/wx-q31?kind=post&sort=newest&next=wx-q32&project=x')).toEqual({ base: '/next/e/', id: 'wx-q31', view: { kind: 'post', sort: 'newest' } })
		expect(at('/e/wx%20q31')).toEqual({ base: '/e/', id: 'wx q31', view: {} })
	})

	it('knows no other page', () => {
		for (const path of ['/', '/e/', '/e/wx-q31/change', '/next/e/wx-q31/a/file.txt', '/topics']) expect(at(path)).toBeNull()
	})

	it('takes an id that is not well written as it is', () => expect(at('/e/%E0')?.id).toBe('%E0'))
})

describe('linksFrom', () => {
	const links = linksFrom({ base: '/next/e/', id: 'wx-q31', view: { history: '1', engine: 'codex', sort: 'oldest' } })

	it('keeps the list from one entry to the next, and back', () => {
		expect(links.entry('wx-q32')).toBe('/next/e/wx-q32?history=1&engine=codex&sort=oldest')
		expect(links.feed).toBe('/?history=1&engine=codex&sort=oldest')
	})

	it('goes to another list with nothing narrowed, on this entry', () => {
		expect(links.list('updates')).toBe('/next/e/wx-q31?kind=post&sort=oldest')
		expect(links.list('to-answer')).toBe('/next/e/wx-q31?sort=oldest')
		expect(links.list('runs')).toBe('/?activity=1&sort=oldest')
	})

	it('finds a line comment on the diff it was made on', () => {
		expect(links.comment('wx-q31', { id: 'c1', commit: 'abc' })).toBe('/e/wx-q31/change?commit=abc#c-c1')
		expect(links.comment('wx-q31', { id: 'c1', commit: 'abc', whole: true })).toBe('/e/wx-q31/change#c-c1')
	})
})

it('tells which list an address is', () => {
	expect([{}, { kind: 'ask' }, { kind: 'post' }, { kind: 'post', history: '1' }, { activity: '1' }].map(listOf)).toEqual(['to-answer', 'to-answer', 'updates', 'done', 'runs'])
})
