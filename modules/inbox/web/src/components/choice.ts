// What a choice question's answer is made of, with no React in it.

export type Option = {
	id: string
	label: string
	// What picking it leads to.
	description?: string
	recommended?: boolean
	// Picked before the person touches anything.
	default?: boolean
}

// What is on the form and not sent yet.
export type Draft = { pick: string | null; comment: string }

// `value` is an option's id, or "other" when the comment is the answer.
export type Answer = { value: string; comment: string | null }

export type Missing = { field: 'pick' | 'comment'; message: string }

// The value of "Other", which every choice offers after the asker's own. The Inbox refuses it as an
// option's id.
export const other = 'other'

// The recommended option leads; the others keep the asker's order.
export function ranked(options: Option[]): Option[] {
	return [...options.filter((option) => option.recommended), ...options.filter((option) => !option.recommended)]
}

export function startingDraft(options: Option[]): Draft {
	return { pick: options.find((option) => option.default)?.id ?? null, comment: '' }
}

// The answer a draft makes, or what it still needs. A comment on its own is an answer.
export function answerOf(draft: Draft): Answer | Missing {
	const comment = draft.comment.trim() || null
	if (draft.pick && draft.pick !== other) return { value: draft.pick, comment }
	if (comment) return { value: other, comment }
	return draft.pick === other
		? { field: 'comment', message: 'Write your answer, or pick one of the options.' }
		: { field: 'pick', message: 'Pick an answer or write one, then send it.' }
}
