// First feature on the spine: the live tree, change events, and a single additive create.
//
// WHAT IS STILL DEFERRED TO PLAN 2, and why the line is drawn here rather than at "no
// writes at all": the dangerous part of syncing bookmarks is the *declarative* direction —
// taking current.json as desired state and computing what to remove. A malformed or
// truncated current.json would then delete real bookmarks, which is why plan 2 owes a
// reconciler plus the >30% loss guard that `bookmarks/scripts/apply.py` already has.
//
// `bookmarks.create` carries none of that risk: it is purely additive and cannot remove or
// overwrite anything, so at worst it leaves one unwanted bookmark. Do NOT add `remove`,
// `move`, or an `apply`/`sync` command here without plan 2's guards.

import { register } from '../registry.js'
import { postEvent } from '../transport.js'

register('bookmarks.tree', async () => {
	// The whole tree, ids included. Plan 2's reconciler needs the ids to emit moves that
	// preserve dateAdded rather than remove-then-recreate.
	return { tree: await chrome.bookmarks.getTree() }
})

register('bookmarks.create', async args => {
	if (!args.url) throw new Error('bookmarks.create needs a url')
	const node = await chrome.bookmarks.create({
		// '1' is the bookmarks bar. Chrome's root ids are fixed: 1=bar, 2=other, 3=mobile.
		parentId: args.parentId || '1',
		title: args.title || args.url,
		url: args.url,
	})
	// Read it back rather than trusting the create result — this is the whole point of
	// going through the API instead of the file: the write is visible immediately, with no
	// restart and no racing Chrome's own save.
	const [readback] = await chrome.bookmarks.get(node.id)
	return { created: node, readback }
})

register('bookmarks.remove', async args => {
	if (!args.id) throw new Error('bookmarks.remove needs an id')
	if (!args.expectUrl) {
		throw new Error('bookmarks.remove needs expectUrl — the url you believe id points at')
	}
	// get() throws if the id is gone, which is the right outcome: a stale id must fail
	// loudly rather than be treated as "already removed, nothing to do".
	const [node] = await chrome.bookmarks.get(args.id)
	if (!node.url) {
		// remove() on a non-empty folder throws anyway, but an empty folder would go
		// silently — and "delete a folder" is a different intent than "delete a bookmark".
		throw new Error(`refusing: ${args.id} is a folder ("${node.title}"), not a bookmark`)
	}
	if (node.url !== args.expectUrl) {
		// The guard that makes this safe. Bookmark ids are small integers Chrome reuses
		// across sessions, so a stale or mistyped id could otherwise point at something
		// real. Requiring the caller to state the url they expect means a wrong id fails
		// instead of deleting an unrelated bookmark.
		throw new Error(
			`refusing: id ${args.id} is ${node.url}, not the expected ${args.expectUrl}`
		)
	}
	await chrome.bookmarks.remove(args.id)
	return { removed: { id: node.id, title: node.title, url: node.url } }
})

register('bookmarks.update', async args => {
	if (!args.id) throw new Error('bookmarks.update needs an id')
	if (!args.expectUrl) {
		throw new Error('bookmarks.update needs expectUrl — the url you believe id points at')
	}
	if (args.title === undefined && args.url === undefined) {
		throw new Error('bookmarks.update needs a title and/or url to change')
	}
	const [node] = await chrome.bookmarks.get(args.id)
	if (!node.url) {
		throw new Error(
			`refusing: ${args.id} is a folder ("${node.title}"); folder rename is not exposed`
		)
	}
	if (node.url !== args.expectUrl) {
		throw new Error(
			`refusing: id ${args.id} is ${node.url}, not the expected ${args.expectUrl}`
		)
	}
	const changes = {}
	if (args.title !== undefined) changes.title = args.title
	if (args.url !== undefined) changes.url = args.url
	const after = await chrome.bookmarks.update(args.id, changes)
	// `before` is not decoration: chrome.bookmarks.onChanged reports only the NEW values,
	// so this reply is the only place the previous title/url is recorded. Without it an
	// unwanted edit is recoverable only from git history of bookmarks/data/current.json.
	return {
		before: { id: node.id, title: node.title, url: node.url },
		after: { id: after.id, title: after.title, url: after.url },
	}
})

register('bookmarks.count', async () => {
	const tree = await chrome.bookmarks.getTree()
	let count = 0
	const walk = nodes =>
		nodes.forEach(node => {
			if (node.url) count++
			if (node.children) walk(node.children)
		})
	walk(tree)
	return { count }
})

// Registered at top level, not inside a function: an event arriving for a terminated
// worker is what revives it, and Chrome only routes events to listeners that were
// registered during the worker's initial evaluation.
const EVENTS = ['onCreated', 'onRemoved', 'onChanged', 'onMoved']

for (const event of EVENTS) {
	chrome.bookmarks[event].addListener((id, info) => {
		// Raw Chrome event names and payloads, deliberately: the journal stays readable
		// against Chrome's own documentation instead of a vocabulary we invented. Note the
		// second argument differs per event (a node for onCreated, a removeInfo for
		// onRemoved, a moveInfo for onMoved), which is why it is stored unshaped.
		postEvent({ event, id, node: info || {} })
	})
}
