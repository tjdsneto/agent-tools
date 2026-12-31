// What a question asks for and what an answer is made of, with no React in it.

export type Option = {
	id: string
	label: string
	// What picking it leads to.
	description?: string
	recommended?: boolean
	// Picked before the person touches anything.
	default?: boolean
}

// How a question is answered.
export type Control =
	| { type: 'choice' | 'multi'; options: Option[] }
	| { type: 'text'; long?: boolean }
	// `revise` renames the second button: "Request changes" when a change is under review.
	| { type: 'approve'; revise?: string }

// What is on the form and not sent yet. The words are the comment, or the answer itself.
export type Draft = { picks: string[]; words: string }

// `value` is an option's id, a list of them, what was written, or "approve" or "revise".
export type Answer = { value: string | string[]; comment: string | null }

export type Missing = { field: 'picks' | 'words'; message: string }

// The value of "Other", which a choice offers after the asker's own options.
export const other = 'other'

export const reviseLabel = (control: Extract<Control, { type: 'approve' }>) => control.revise ?? 'Revise'

// The recommended option leads; the others keep the asker's order.
export function ranked(options: Option[]): Option[] {
	return [...options.filter((option) => option.recommended), ...options.filter((option) => !option.recommended)]
}

export function startingDraft(control: Control): Draft {
	const options = 'options' in control ? control.options : []
	return { picks: options.filter((option) => option.default).map((option) => option.id), words: '' }
}

// Whether the words are the answer, and not a comment beside it.
export function wordsAnswer(control: Control, draft: Draft): boolean {
	return control.type === 'text' || (control.type === 'choice' && draft.picks[0] === other)
}

// The answer a draft makes, or what it still needs. `pressed` is the button that sent it. `said`: he
// wrote what to change elsewhere, on lines of the diff, so asking for changes needs no words here.
export function answerOf(control: Control, draft: Draft, pressed?: 'approve' | 'revise', said = false): Answer | Missing {
	const words = draft.words.trim() || null
	switch (control.type) {
		case 'text':
			return words ? { value: words, comment: null } : { field: 'words', message: 'Write your answer, then send it.' }
		case 'approve':
			if (pressed === 'revise' && !words && !said) return { field: 'words', message: `Say what to change here, then press ${reviseLabel(control)}.` }
			return { value: pressed ?? 'approve', comment: words }
		case 'multi':
			if (!draft.picks.length) return { field: 'picks', message: 'Pick at least one, then send it.' }
			return { value: control.options.map((option) => option.id).filter((id) => draft.picks.includes(id)), comment: words }
		case 'choice': {
			const [pick] = draft.picks
			if (pick && pick !== other) return { value: pick, comment: words }
			// Words on their own are an answer.
			if (words) return { value: other, comment: words }
			return pick === other
				? { field: 'words', message: 'Write your answer, or pick one of the options.' }
				: { field: 'picks', message: 'Pick an answer or write one, then send it.' }
		}
	}
}

// An answer in the words it was given in: a line for each option, and the comment beside them.
export function inWords(control: Control, answer: Answer): { lines: string[]; comment: string | null } {
	const values = [answer.value].flat()
	if (control.type === 'approve') return { lines: values.map((value) => (value === 'revise' ? reviseLabel(control) : 'Approve')), comment: answer.comment }
	if (control.type === 'text') return { lines: values, comment: answer.comment }
	// "Other" says nothing; the comment is what was answered.
	if (values[0] === other && answer.comment) return { lines: [answer.comment], comment: null }
	return { lines: values.map((value) => control.options.find((option) => option.id === value)?.label ?? value), comment: answer.comment }
}
