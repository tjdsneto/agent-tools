import { inWords, startingDraft, type Control, type Draft } from '../components/answer'
import type { AnsweredCardProps } from '../components/AnsweredCard'
import type { Project } from '../components/Avatar'
import type { FeedRowProps } from '../components/FeedRow'
import type { FilterField } from '../components/Filters'
import type { LineComment } from '../components/LineComments'
import type { RelatedEntry } from '../components/RelatedEntries'
import { noReview, type Review } from '../components/review'
import type { Session } from '../components/SessionChip'
import type { Message } from '../components/Thread'
import type { ViewTab } from '../components/ViewTabs'
import { listOf, lists, type Links, type View } from './address'
import type { CommentJson, EntryJson, FeedJson, ProjectJson, RowJson, SessionJson, State } from './json'

// From what the Inbox says to what the components show. Nothing here keeps anything.

export function projectOf({ name, initials, emoji, picture }: ProjectJson): Project {
	return { name, initials, emoji: emoji ?? undefined, picture: picture ?? undefined }
}

function modeOf({ attended, run }: SessionJson): Session['mode'] {
	if (attended === null) return undefined
	if (attended) return 'attended'
	return run ? 'autopilot' : 'unattended'
}

// Who asked, by the name it has in the project, and the chip that says how to reach it.
export function askerOf(session: SessionJson | null, workingOn?: string | null): { name?: string; session?: Session } {
	if (!session) return {}
	const { agent, item, script, title, last_seen } = session
	return {
		name: agent ? (item ? `${agent} on ${item}` : agent) : (script ?? undefined),
		session: {
			mode: modeOf(session),
			harness: session.engine ?? undefined,
			href: session.url ?? undefined,
			details: [title, workingOn && `Working on: ${workingOn}`, last_seen && `Last seen ${last_seen.ago}`].filter((line) => typeof line === 'string'),
		},
	}
}

const questionsOf = (blocker: NonNullable<RowJson['blocker']>, links: Links) =>
	blocker.questions.map(({ id, title, item }) => ({ id, title, task: item, href: links.entry(id) }))

export function feedRow(row: RowJson, open: string, links: Links, mixed: boolean): FeedRowProps {
	const { trouble } = row
	const { name, session } = askerOf(row.session)
	return {
		id: row.id,
		kind: row.kind === 'ask' ? 'question' : 'report',
		title: row.title,
		href: links.entry(row.id),
		project: projectOf(row.project),
		asker: name,
		session,
		when: row.created.text,
		at: row.created.at,
		urgent: row.priority === 'urgent',
		trouble: trouble ? (trouble.is === 'held' ? { is: 'held', until: trouble.until ?? undefined } : { is: trouble.is }) : undefined,
		suggested: row.suggested ?? undefined,
		answer: row.answer ?? undefined,
		unread: row.state === 'unread',
		together: row.blocker ? questionsOf(row.blocker, links) : undefined,
		current: row.id === open || row.blocker?.questions.some(({ id }) => id === open),
		mixed,
	}
}

// A state the header has to say: it ended, and nobody answered it.
const ended: State[] = ['expired', 'withdrawn', 'superseded', 'archived']

export function headerOf(entry: EntryJson, project: ProjectJson) {
	const { name, session } = askerOf(entry.session, entry.working_on)
	const { created, priority } = entry
	return {
		id: entry.id,
		title: entry.title,
		project: projectOf(project),
		asker: name ?? entry.session?.title ?? undefined,
		session,
		when: created.text,
		ago: created.ago,
		at: created.at,
		// Low is what a report ordinarily is.
		priority: priority === 'urgent' || (priority === 'low' && entry.kind === 'ask') ? priority : undefined,
		ended: ended.includes(entry.state) ? (entry.state_text ?? undefined) : undefined,
	}
}

export function controlOf({ type, options, long, revise }: NonNullable<EntryJson['control']>): Control {
	switch (type) {
		case 'text':
			return { type, long }
		case 'approve':
			return { type, revise: revise ?? undefined }
		default:
			return { type, options }
	}
}

export function lineComments(entry: EntryJson, comments: CommentJson[], links: Links): LineComment[] {
	return comments.map((comment) => ({ id: comment.id, place: comment.label, text: comment.text, href: links.comment(entry.id, comment) }))
}

export function answeredOf(entry: EntryJson, links: Links): AnsweredCardProps | null {
	const { answer, control } = entry
	if (!answer) return null
	const { value, words, comment, comments, delivery, from, sent } = answer
	const said = control ? inWords(controlOf(control), { value, comment }) : { lines: words, comment }
	return { lines: said.lines, comment: said.comment, lineComments: lineComments(entry, comments, links), delivery, from, when: sent?.text ?? '', at: sent?.at ?? '' }
}

export function messagesOf(thread: EntryJson['thread']): Message[] {
	return thread.map((message) => {
		const sent = { id: message.seq, when: message.sent.text, at: message.sent.at }
		return message.from === 'me'
			? { ...sent, from: 'me', text: message.text, delivered: message.delivered }
			: { ...sent, from: 'agent', html: message.text_html, newPage: message.new_page }
	})
}

const stateTones: Partial<Record<State, Pick<NonNullable<RelatedEntry['state']>, 'tone' | 'ticks'>>> = {
	answered: { tone: 'blue', ticks: 'one' },
	delivered: { tone: 'green', ticks: 'two' },
	undelivered: { tone: 'red' },
	unread: { tone: 'blue' },
	// Only a held question has words for being open.
	open: { tone: 'amber' },
}

export function relatedOf(entries: EntryJson['related']['entries'], links: Links): RelatedEntry[] {
	return entries.map(({ id, title, state, state_text, created }) => ({
		id,
		title,
		href: links.entry(id),
		ago: created.ago,
		at: created.at,
		state: state_text ? { text: state_text, ...(stateTones[state] ?? { tone: 'grey' }) } : undefined,
	}))
}

export function blockerOf({ blocker }: EntryJson, links: Links) {
	return blocker && { name: blocker.key, questions: questionsOf(blocker, links) }
}

export function reviewOf({ review }: EntryJson): Review {
	return review ? { verdict: review.verdict, tags: review.tags ?? [], note: review.note ?? '' } : noReview
}

// Whether no session is left to hear an answer, or anything else.
export const isDead = (entry: EntryJson) => entry.trouble?.is === 'unanswerable'

export const canImprove = (entry: EntryJson) => entry.can.improve && !isDead(entry)

export const startOf = (entry: EntryJson): Draft => (entry.control ? startingDraft(controlOf(entry.control)) : { picks: [], words: '' })

// Something he picked or wrote, which a change on the page must not carry off.
export function touched(draft: Draft | undefined, start: Draft): boolean {
	return Boolean(draft && (draft.words || draft.picks.join() !== start.picks.join()))
}

export function tabsOf(view: View, links: Links, counts?: FeedJson['counts']): ViewTab[] {
	const current = listOf(view)
	const waiting: Partial<Record<string, Pick<ViewTab, 'count' | 'of'>>> = counts
		? { 'to-answer': { count: counts.to_answer, of: counts.to_answer === 1 ? 'question' : 'questions' }, updates: { count: counts.updates, of: 'unread' } }
		: {}
	return lists.map(({ name, label }) => ({ label, href: links.list(name), current: name === current, ...waiting[name] }))
}

const orders = [
	['needs', 'Needs you first'],
	['newest', 'Newest'],
	['oldest', 'Oldest'],
	['urgent', 'Urgent first'],
	['updated', 'Last activity'],
]

const options = (pairs: string[][], any?: string) => [...(any ? [['', any]] : []), ...pairs].map(([value, label]) => ({ value, label }))
const same = (values: string[]) => values.map((value) => [value, value])

export function filtersOf(view: View, sort: string, intents: { id: string; title: string }[] = []): FilterField[] {
	const known = intents.map(({ id, title }) => [id, title])
	// One the list has no entry of any more is still what narrows it.
	if (view.intent && !intents.some(({ id }) => id === view.intent)) known.unshift([view.intent, view.intent])
	return [
		{ key: 'kind', label: 'Type', value: view.kind ?? '', options: options([['ask', 'Question'], ['post', 'Report']], 'Any type') },
		{ key: 'engine', label: 'Engine', value: view.engine ?? '', options: options(same(['claude', 'codex', 'cursor']), 'Any engine') },
		{ key: 'state', label: 'State', value: view.state ?? '', options: options(same(['open', 'unread', 'answered', 'delivered', 'undelivered', 'expired', 'read']), 'Any state') },
		...(known.length ? [{ key: 'intent', label: 'Intent', value: view.intent ?? '', options: options(known, 'Any intent') }] : []),
		{ key: 'sort', label: 'Sort by', value: sort, options: options(orders) },
	]
}

// How many filters narrow the list further than the list itself does. The order is not one.
export function narrowedBy(view: View): number {
	const list = listOf(view)
	// What each list shows before anything is picked.
	const usual: View = list === 'updates' ? { kind: 'post' } : list === 'to-answer' ? { kind: 'ask', state: 'open' } : {}
	return (['kind', 'engine', 'state', 'intent'] as const).filter((key) => view[key] && view[key] !== usual[key]).length
}
