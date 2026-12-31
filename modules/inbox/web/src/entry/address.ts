// The address of an entry's page: which entry, and the list it was opened from.

const keys = ['activity', 'kind', 'state', 'history', 'engine', 'intent', 'group', 'sort'] as const

export type View = Partial<Record<(typeof keys)[number], string>>

// `base` is where the Inbox serves the page: "/e/", or "/next/e/", where it was before it took over.
export type Place = { base: string; id: string; view: View }

export function placeAt({ pathname, search }: Pick<Location, 'pathname' | 'search'>): Place | null {
	const [, base, id] = /^((?:\/next)?\/e\/)([^/]+)$/.exec(pathname) ?? []
	if (!id) return null
	const said = new URLSearchParams(search)
	const view: View = {}
	for (const key of keys) {
		const value = said.get(key)
		if (value) view[key] = value
	}
	try {
		return { base, id: decodeURIComponent(id), view }
	} catch {
		return { base, id, view }
	}
}

export function queryOf(view: View): string {
	const said = new URLSearchParams()
	for (const key of keys) if (view[key]) said.set(key, view[key])
	return said.size ? `?${said}` : ''
}

// The Inbox's four lists, and what the address says for each one.
export const lists = [
	{ name: 'to-answer', label: 'To answer', view: {} },
	{ name: 'updates', label: 'Updates', view: { kind: 'post' } },
	{ name: 'runs', label: 'Runs', view: { activity: '1' } },
	{ name: 'done', label: 'Done', view: { history: '1' } },
] as const satisfies { name: string; label: string; view: View }[]

export type ListName = (typeof lists)[number]['name']

export function listOf(view: View): ListName {
	if (view.activity === '1') return 'runs'
	if (view.history) return 'done'
	return view.kind === 'post' ? 'updates' : 'to-answer'
}

// A list with nothing narrowed. How it is grouped and sorted goes along.
export function plain(name: ListName, { group, sort }: View): View {
	return { ...lists.find((list) => list.name === name)!.view, group, sort }
}

const addressOf = ({ base, id, view }: Place) => `${base}${encodeURIComponent(id)}${queryOf(view)}`

// Every link the page draws. They keep the list he is going through.
export function linksFrom(place: Place) {
	const { base, view } = place
	// The diff and the commits are pages the Inbox writes itself, and those have one address.
	const page = (id: string) => `/e/${encodeURIComponent(id)}`
	return {
		feed: `/${queryOf(view)}`,
		entry: (id: string) => addressOf({ base, id, view }),
		// The runs have no list beside an entry.
		list: (name: ListName) => (name === 'runs' ? `/${queryOf(plain(name, view))}` : addressOf({ ...place, view: plain(name, view) })),
		commits: (id: string) => `${page(id)}/commits${queryOf(view)}`,
		changes: (id: string) => `${page(id)}/change${queryOf(view)}`,
		// A comment made on the whole branch is not on the page of one commit.
		comment: (id: string, comment: { id: string; commit: string | null; whole?: boolean }) =>
			`${page(id)}/change${comment.whole || !comment.commit ? '' : `?commit=${encodeURIComponent(comment.commit)}`}#c-${comment.id}`,
	}
}

export type Links = ReturnType<typeof linksFrom>
