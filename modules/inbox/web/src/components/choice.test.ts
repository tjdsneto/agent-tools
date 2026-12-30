import { expect, test } from 'vitest'
import { answerOf, ranked, startingDraft, type Option } from './choice'

const options: Option[] = [
	{ id: 'a', label: 'A' },
	{ id: 'b', label: 'B', default: true },
	{ id: 'c', label: 'C', recommended: true },
]

test('the recommended option leads and the others keep their order', () => {
	expect(ranked(options).map((option) => option.id)).toEqual(['c', 'a', 'b'])
	expect(options.map((option) => option.id)).toEqual(['a', 'b', 'c'])
})

test('the form starts with the default option, or with none', () => {
	expect(startingDraft(options)).toEqual({ pick: 'b', comment: '' })
	expect(startingDraft([options[0]])).toEqual({ pick: null, comment: '' })
})

test.each([
	[{ pick: 'a', comment: '' }, { value: 'a', comment: null }],
	[{ pick: 'a', comment: '  why \n' }, { value: 'a', comment: 'why' }],
	[{ pick: 'other', comment: 'mine' }, { value: 'other', comment: 'mine' }],
	[{ pick: null, comment: 'mine' }, { value: 'other', comment: 'mine' }],
])('%j is an answer', (draft, answer) => {
	expect(answerOf(draft)).toEqual(answer)
})

test.each([
	[{ pick: null, comment: '' }, 'pick'],
	[{ pick: null, comment: ' \n ' }, 'pick'],
	[{ pick: 'other', comment: '  ' }, 'comment'],
])('%j still needs something', (draft, field) => {
	expect(answerOf(draft)).toMatchObject({ field })
})
