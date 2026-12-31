import type { Control } from '../components/answer'
import type { ReviewDialogProps } from '../components/ReviewDialog'
import type { Rating } from '../components/Summary'
import type { ShownFile } from '../components/FilesShown'

// What the Inbox answers on /api/e/<id> and /api/feed (../../../src/agent_inbox/api.py). A field whose
// name ends in _html holds HTML made there; every other string is plain text.

export type When = { at: string; text: string; hour: string; ago: string }

export type ProjectJson = { name: string; initials: string; picture: string | null; emoji: string | null; colour: string | null }

export type SessionJson = {
	id: string | null
	engine: string | null
	// How it was running: with someone in the chat, with nobody, or started by the ana daemon.
	mode: 'attended' | 'unattended' | 'autopilot' | null
	agent: string | null
	item: string | null
	script: string | null
	state: 'live' | 'idle' | 'ended' | 'unknown' | null
	url: string | null
	title: string | null
	project: string | null
	last_seen: When | null
}

export type State = 'open' | 'answered' | 'delivered' | 'undelivered' | 'expired' | 'withdrawn' | 'superseded' | 'unread' | 'read' | 'archived'

type Trouble = { is: 'held' | 'unanswerable' | 'not-delivered'; until: string | null }

type Blocker = { key: string; questions: { id: string; title: string; item: string }[] }

type Topic = { id: string; title: string; kind: string | null }

export type RowJson = {
	id: string
	kind: 'ask' | 'post'
	title: string
	priority: 'urgent' | 'normal' | 'low'
	state: State
	state_text: string | null
	created: When
	project: ProjectJson
	session: SessionJson | null
	trouble: Trouble | null
	suggested: string | null
	answer: string | null
	blocker: Blocker | null
}

type Section = { title: string | null; rows: RowJson[]; sections: Section[] }

export type FeedJson = {
	view: { name: 'to-answer' | 'updates' | 'runs' | 'done'; project: string | null; sort: string }
	counts: { to_answer: number; updates: number }
	projects: { key: string; name: string; registered: boolean }[]
	// The Runs view has none of these.
	intents?: { id: string; title: string }[]
	sections?: Section[]
	next?: string | null
}

export type CommentJson = { id: string; label: string; text: string; commit: string | null; whole?: boolean }

export type MessageJson = { seq: number; sent: When } & (
	| { from: 'me'; text: string; delivered: boolean }
	| { from: 'agent'; text_html: string; new_page: boolean }
)

export type DeliveryJson =
	| { is: 'sent'; now: boolean }
	| { is: 'saved'; for: string }
	| { is: 'delivered'; resumed: boolean }
	| { is: 'held'; command: string }
	| { is: 'failed' }

export type EntryJson = {
	id: string
	kind: 'ask' | 'post'
	class: string | null
	title: string
	priority: 'urgent' | 'normal' | 'low'
	state: State
	state_text: string | null
	created: When
	project: ProjectJson
	source_text: string | null
	links: { url: string; label: string; note: string | null }[]
	session: SessionJson | null
	working_on: string | null
	topic_path: Topic[]
	trouble: Trouble | null
	can: { answer: boolean; follow_up: boolean; improve: boolean; dismiss: boolean }
	follow_up_agent: string | null
	summary_html: string | null
	summary_rating: Rating | null
	summary_mark: string | null
	digest_html: string | null
	fold: { label: string; context_html: string | null; detail_html: string | null } | null
	frame: {
		src: string
		sandbox: string
		choices: string[] | null
		images: Record<string, { url: string; size?: number }>
		files: { name: string; url: string }[]
	} | null
	files: { name: string; kind: ShownFile['kind']; size: number; url: string; provider: string | null }[]
	control: {
		type: 'choice' | 'multi' | 'text' | 'approve'
		options: Extract<Control, { type: 'choice' | 'multi' }>['options']
		long: boolean
		revise: string | null
	} | null
	blocker: Blocker | null
	answer: {
		value: string | string[]
		words: string[]
		comment: string | null
		comments: CommentJson[]
		from: string
		sent: When | null
		delivery: DeliveryJson
	} | null
	thread: MessageJson[]
	followup_held: boolean
	change: {
		item: { id: string; title: string; url?: string | null; filed?: string | null } | null
		branch: string
		target: string
		worktree: { path: string; open_url: string | null; editor: string } | null
		gone: { what: string; name: string; repo: string } | null
		size: { commits: number; files: number; added: number; removed: number } | null
		drafts: CommentJson[]
	} | null
	improve: { status: 'starting' | 'running' | 'waiting' | 'failed' | 'done'; round: number; error: string | null } | null
	review: { verdict: NonNullable<ReviewDialogProps['review']['verdict']>; note?: string | null; tags?: string[] } | null
	related: { label: string; entries: { id: string; title: string; state: State; state_text: string | null; created: When }[] }
}
