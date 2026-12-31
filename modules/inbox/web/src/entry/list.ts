import type { EntryJson, FeedJson, RowJson } from './json'

// The list beside an entry: what is in it, and what comes next.

type Section = NonNullable<FeedJson['sections']>[number]

export function rowsOf(feed: FeedJson): RowJson[] {
	const flat = (sections: Section[]): RowJson[] => sections.flatMap(({ rows, sections }) => [...rows, ...flat(sections)])
	return flat(feed.sections ?? [])
}

// A row stands for every question on its blocker.
export const holds = (row: RowJson, id: string) => row.id === id || Boolean(row.blocker?.questions.some((question) => question.id === id))

// A newer list, with the rows that must not go from under him: the entry that is open, which leaves a list
// of unread reports as he opens it, and the row the keyboard is on. Each keeps its place.
export function kept(rows: RowJson[], before: RowJson[], ids: (string | null)[]): RowJson[] {
	const list = [...rows]
	for (const id of ids) {
		const was = id === null ? -1 : before.findIndex((row) => holds(row, id))
		if (was < 0 || list.some((row) => holds(row, before[was].id) || holds(row, id!))) continue
		let after = -1
		for (let i = was - 1; i >= 0 && after < 0; i--) after = list.findIndex((row) => row.id === before[i].id)
		list.splice(after + 1, 0, before[was])
	}
	return list
}

function rowOf(entry: EntryJson): RowJson {
	const open = entry.kind === 'ask' && entry.state === 'open'
	const { id, kind, title, priority, state, state_text, created, project, session, trouble } = entry
	return {
		id, kind, title, priority, state, state_text, created, project, session, trouble,
		suggested: (open && entry.control?.options.find((option) => option.recommended)?.label) || null,
		answer: entry.answer?.words.join(', ') ?? null,
		blocker: null,
	}
}

// The list as the page shows it: the open entry is in it, and says what its own page says.
export function withOpen(rows: RowJson[], entry: EntryJson): RowJson[] {
	const own = rowOf(entry)
	if (!rows.some((row) => holds(row, entry.id))) return [own, ...rows]
	return rows.map((row) => (row.id === entry.id ? { ...own, project: row.project, blocker: own.state === 'open' ? row.blocker : null } : row))
}

// The entry after this one that is still to be seen. `more`: the list goes on past what is here, so at its
// end nobody knows yet. `done`: the questions an answer has just closed.
export function nextOf(rows: RowJson[], id: string, more: boolean, done: string[] = []): { id: string } | 'end' | undefined {
	const here = rows.findIndex((row) => holds(row, id))
	if (here < 0) return undefined
	const next = rows.slice(here + 1).find((row) => !done.includes(row.id))
	return next ? { id: next.id } : more ? undefined : 'end'
}
