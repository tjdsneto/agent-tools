import { expect, test } from 'vitest'
import { answerOf, inWords, ranked, startingDraft, type Answer, type Control, type Draft, type Option } from './answer'

const options: Option[] = [
	{ id: 'a', label: 'A' },
	{ id: 'b', label: 'B', default: true },
	{ id: 'c', label: 'C', recommended: true },
]
const choice: Control = { type: 'choice', options }
const multi: Control = { type: 'multi', options }
const text: Control = { type: 'text' }
const approve: Control = { type: 'approve' }

test('the recommended option leads and the others keep their order', () => {
	expect(ranked(options).map((option) => option.id)).toEqual(['c', 'a', 'b'])
	expect(options.map((option) => option.id)).toEqual(['a', 'b', 'c'])
})

test('the form starts with the default option, or with none', () => {
	expect(startingDraft(choice)).toEqual({ picks: ['b'], words: '' })
	expect(startingDraft({ type: 'multi', options: [options[0]] })).toEqual({ picks: [], words: '' })
	expect(startingDraft(text)).toEqual({ picks: [], words: '' })
})

const answers: [Control, Draft, 'approve' | 'revise' | undefined, Answer][] = [
	[choice, { picks: ['a'], words: '' }, undefined, { value: 'a', comment: null }],
	[choice, { picks: ['a'], words: '  why \n' }, undefined, { value: 'a', comment: 'why' }],
	[choice, { picks: ['other'], words: 'mine' }, undefined, { value: 'other', comment: 'mine' }],
	[choice, { picks: [], words: 'mine' }, undefined, { value: 'other', comment: 'mine' }],
	[multi, { picks: ['c', 'a'], words: 'both' }, undefined, { value: ['a', 'c'], comment: 'both' }],
	[text, { picks: [], words: ' mine ' }, undefined, { value: 'mine', comment: null }],
	[approve, { picks: [], words: '' }, 'approve', { value: 'approve', comment: null }],
	[approve, { picks: [], words: 'after midnight' }, 'approve', { value: 'approve', comment: 'after midnight' }],
	[approve, { picks: [], words: 'after midnight' }, 'revise', { value: 'revise', comment: 'after midnight' }],
]
test.each(answers)('%j with %j, sent by %s, is an answer', (control, draft, pressed, answer) => {
	expect(answerOf(control, draft, pressed)).toEqual(answer)
})

const unfinished: [Control, Draft, 'approve' | 'revise' | undefined, string][] = [
	[choice, { picks: [], words: '' }, undefined, 'picks'],
	[choice, { picks: [], words: ' \n ' }, undefined, 'picks'],
	[choice, { picks: ['other'], words: '  ' }, undefined, 'words'],
	[multi, { picks: [], words: 'both' }, undefined, 'picks'],
	[text, { picks: [], words: ' ' }, undefined, 'words'],
	[approve, { picks: [], words: ' ' }, 'revise', 'words'],
]
test.each(unfinished)('%j with %j, sent by %s, still needs something', (control, draft, pressed, field) => {
	expect(answerOf(control, draft, pressed)).toMatchObject({ field })
})

test('an answer is shown in the words it was given in', () => {
	expect(inWords(choice, { value: 'a', comment: 'why' })).toEqual({ lines: ['A'], comment: 'why' })
	expect(inWords(choice, { value: 'other', comment: 'mine' })).toEqual({ lines: ['mine'], comment: null })
	expect(inWords(multi, { value: ['a', 'c'], comment: null })).toEqual({ lines: ['A', 'C'], comment: null })
	expect(inWords(text, { value: 'mine', comment: null })).toEqual({ lines: ['mine'], comment: null })
	expect(inWords(approve, { value: 'approve', comment: null })).toEqual({ lines: ['Approve'], comment: null })
	expect(inWords({ type: 'approve', revise: 'Request changes' }, { value: 'revise', comment: 'why' })).toEqual({ lines: ['Request changes'], comment: 'why' })
	// The asker changed the options after the answer.
	expect(inWords(choice, { value: 'gone', comment: null })).toEqual({ lines: ['gone'], comment: null })
})

test('comments on lines of the diff say what to change, so no words are needed', () => {
	expect(answerOf(approve, { picks: [], words: '' }, 'revise', true)).toEqual({ value: 'revise', comment: null })
})
