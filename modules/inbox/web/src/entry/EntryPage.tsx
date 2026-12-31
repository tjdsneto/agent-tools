import { useEffect, useEffectEvent, useLayoutEffect, useRef, useState } from 'react'
import type { Answer, Draft } from '../components/answer'
import { Button } from '../components/Button'
import { EntryLoading } from '../components/EntryLoading'
import { EntryProblem } from '../components/EntryProblem'
import { FeedRow } from '../components/FeedRow'
import { ReviewDialog } from '../components/ReviewDialog'
import type { Review } from '../components/review'
import { SideList, SideLoading, SideNote } from '../components/SideList'
import { StaleToast } from '../components/StaleToast'
import { TopBar } from '../components/TopBar'
import { ImageViewer, TextViewer } from '../components/Viewer'
import { WriteDialog } from '../components/WriteDialog'
import { linksFrom, listOf, plain, type Place, type View } from './address'
import styles from './EntryPage.module.css'
import { EntryView } from './EntryView'
import type { RowJson } from './json'
import { nextOf, withOpen } from './list'
import { inbox, sentence, type Fields, type Server } from './server'
import { canImprove, feedRow, filtersOf, isDead, narrowedBy, reviewOf, startOf, tabsOf, touched } from './shown'
import { useEntry } from './useEntry'
import { useList } from './useList'
import { useNews } from './useNews'
import { useOpenEntry } from './useOpenEntry'
import { usePane } from './usePane'

export type EntryPageProps = {
	place: Place
	// How far down it was when he left it.
	top?: number
	// Goes to an address: another entry, or a list of the Inbox. `instead`: Back skips where he was.
	onGo: (href: string, instead?: boolean) => void
	server?: Server
}

// What he wrote and has not sent. It stays with its entry while he goes from one to the other.
type Unsent = { answer?: Draft; followUp?: string; improve?: string; review?: Review }

const withdraw = 'Withdraw this question? The agent stops waiting for an answer.'

// An entry's page: the bar, the list it was opened from, and the entry.
export function EntryPage({ place, top = 0, onGo, server = inbox }: EntryPageProps) {
	const { id } = place
	const { asked, entry: newest, problem, refresh, retry, trying } = useEntry(id, server)
	const waiting = asked !== id
	// A run is on none of the lists; the bar shows it under Runs.
	const isRun = newest?.class === 'activity'
	const view: View = isRun ? { ...place.view, activity: '1' } : place.view
	const links = linksFrom({ ...place, view })

	const pane = usePane(id)
	const heading = useRef<HTMLHeadingElement>(null)
	const main = useRef<HTMLElement>(null)
	// The row the keyboard is on.
	const held = (rows: RowJson[]) => {
		const href = document.activeElement?.closest('nav li')?.querySelector('a')?.getAttribute('href')
		return rows.find((row) => links.entry(row.id) === href)?.id ?? null
	}
	const list = useList(view, id, server, held)

	const [unsent, setUnsent] = useState<Record<string, Unsent>>({})
	const mine = unsent[newest?.id ?? id] ?? {}
	const write = (more: Unsent) => newest && setUnsent((all) => ({ ...all, [newest.id]: { ...all[newest.id], ...more } }))

	const typed = Boolean(newest && touched(mine.answer, startOf(newest)))
	const { open, stale, catchUp, patch, send, sendAndStay, rate, view: viewFile, markRead } = useOpenEntry(newest, typed, server, refresh)
	const entry = open?.shown
	const busy = Boolean(open?.act && !open.act.failure)

	const rows = list.rows && entry && !waiting ? withOpen(list.rows, entry) : list.rows
	const next = rows && !isRun ? nextOf(rows, id, Boolean(list.feed?.next)) : isRun ? 'end' : undefined

	useNews(server, () => {
		void refresh()
		void list.refresh()
	})

	// An old id is answered with the entry it is for now, and the address follows.
	const rename = useEffectEvent((to: string) => onGo(links.entry(to), true))
	useEffect(() => {
		if (!waiting && newest && newest.id !== id) rename(newest.id)
	}, [waiting, newest, id])

	useEffect(() => {
		document.title = entry && !waiting ? entry.title : 'Inbox'
	}, [entry, waiting])

	// An entry that takes the place of another, or of a problem, is read from its title. The first one of a
	// visit leaves the focus where the browser put it.
	const missing = Boolean(problem) && !waiting
	const openId = missing ? null : open?.id
	const arrived = useRef<string | null>(undefined)
	const settle = useEffectEvent(() => window.scrollTo(0, top))
	useLayoutEffect(() => {
		if (openId === undefined || openId === arrived.current) return
		if (openId && arrived.current !== undefined) heading.current?.focus({ preventScroll: true })
		arrived.current = openId
		settle()
	}, [openId])

	// The list is asked first: a report leaves the unread ones once it is marked, and its place with it.
	const listed = Boolean(list.rows) || list.failed
	const unread = entry && !waiting && entry.kind === 'post' && entry.state === 'unread' && !isRun ? entry.id : null
	const mark = useEffectEvent(markRead)
	useEffect(() => {
		if (unread && listed) void mark()
	}, [unread, listed])

	// He is at the end of the part of the list that is here, and it goes on.
	const reached = useRef('')
	const reach = useEffectEvent(() => void list.refresh())
	const atEnd = rows !== null && !waiting && next === undefined
	useEffect(() => {
		if (!atEnd || reached.current === id) return
		reached.current = id
		reach()
	}, [atEnd, id])

	// Where an answer or a dismissal leads: the entry after this one, or back to the list. `list` is the one
	// from before he sent it, which still has this entry.
	function goOn(list: RowJson[] | null, done: string[]) {
		const to = list ? nextOf(list, id, false, done) : 'end'
		onGo(to && to !== 'end' ? links.entry(to.id) : links.feed)
	}

	async function answer({ value, comment }: Answer) {
		const fields: Fields = [value].flat().map((one) => ['value', one])
		if (comment) fields.push(['comment', comment])
		// He can be faster than the list.
		const before = rows ?? list.coming()
		const done = await send('answer', 'answer', fields, { value, comment })
		if (!done) return
		write({ answer: undefined })
		goOn(await before, done)
	}

	async function dismiss() {
		if (!entry || waiting || busy || !entry.can.dismiss) return
		// It ends the wait of whoever asked, and there is no way back.
		if (entry.kind === 'ask' && entry.state === 'open' && !isDead(entry) && !window.confirm(withdraw)) return
		const before = rows ?? list.coming()
		if (await send('dismiss', 'dismiss')) goOn(await before, [entry.id])
	}

	const keyed = useEffectEvent((event: KeyboardEvent) => {
		if (event.metaKey || event.ctrlKey || event.altKey || event.repeat || event.defaultPrevented) return
		if (document.querySelector('dialog[open]') || (event.target as Element).closest?.('input, textarea, select, [contenteditable]')) return
		const act = {
			j: () => next && onGo(next === 'end' ? links.feed : links.entry(next.id)),
			k: () => onGo(links.feed),
			e: () => void dismiss(),
			l: () => !isRun && pane.toggle(),
		}[event.key.toLowerCase()]
		if (!act) return
		event.preventDefault()
		act()
	})
	useEffect(() => {
		const press = (event: KeyboardEvent) => keyed(event)
		document.addEventListener('keydown', press)
		return () => document.removeEventListener('keydown', press)
	}, [])

	// A clip he plays or moves would go back to its start if the page changed under it. These events do not
	// bubble.
	const played = useEffectEvent(() => patch({ playing: true }))
	useEffect(() => {
		const box = main.current!
		const play = () => played()
		box.addEventListener('play', play, true)
		box.addEventListener('seeking', play, true)
		return () => {
			box.removeEventListener('play', play, true)
			box.removeEventListener('seeking', play, true)
		}
	}, [])

	function filter(key: string, value: string) {
		if (key === 'sort') void server.remember(id, { sort: value })
		onGo(linksFrom({ ...place, view: { ...view, [key]: value || undefined } }).entry(id), true)
	}

	async function pickProject(project: string | null) {
		await server.remember(id, { project })
		void list.refresh(true)
	}

	const feed = list.feed
	const showsList = pane.open && !isRun
	const dismissHere = entry && (isDead(entry) || entry.state === 'undelivered')
	const { dialog, viewed, act } = open ?? {}
	const sending = busy && act?.is
	const failure = (...acts: string[]) => (act && acts.includes(act.is) ? act.failure : undefined)
	// The rows say which kind they are only where the list holds both.
	const mixed = rows ? new Set(rows.map(({ kind }) => kind)).size > 1 : false

	const side = showsList && (
		<SideList as={pane.as} current={id} width={pane.width} onWidthChange={pane.resize} onClose={pane.closeDrawer}>
			{rows ? (
				<ul>
					{rows.map((row) => (
						<FeedRow key={row.id} {...feedRow(row, id, links, mixed)} />
					))}
				</ul>
			) : list.failed ? (
				<SideNote>
					<p>The list did not load.</p>
					<Button onClick={() => void list.refresh()}>Try again</Button>
				</SideNote>
			) : (
				<SideLoading />
			)}
		</SideList>
	)

	return (
		<>
			<TopBar
				back={links.feed}
				picker={feed && !isRun ? { projects: feed.projects, value: feed.view.project, onChange: (project) => void pickProject(project) } : undefined}
				tabs={tabsOf(view, links, feed?.counts)}
				filters={
					isRun
						? undefined
						: {
								fields: filtersOf(view, view.sort ?? feed?.view.sort ?? 'needs', feed?.intents),
								on: narrowedBy(view),
								onChange: filter,
								onClear: () => onGo(linksFrom({ ...place, view: plain(listOf(view), view) }).entry(id), true),
							}
				}
				list={isRun ? undefined : { open: pane.open, onToggle: pane.toggle }}
				more={
					entry && !missing
						? [
								...(entry.can.dismiss && !dismissHere ? [{ label: 'Dismiss', shortcut: 'E', onSelect: () => void dismiss(), disabled: busy }] : []),
								...(canImprove(entry) ? [] : [{ label: 'Leave feedback', onSelect: () => patch({ dialog: 'review' }) }]),
							]
						: []
				}
				next={next && (next === 'end' ? { href: links.feed, last: true } : { href: links.entry(next.id) })}
			/>
			<div className={styles.body}>
				{pane.as === 'column' && side}
				<main ref={main} className={styles.main} inert={pane.as === 'drawer' && showsList} aria-busy={waiting || undefined}>
					{problem && missing ? (
						problem.is === 'missing' ? (
							<EntryProblem is="missing" id={id} back={links.feed} />
						) : (
							<EntryProblem is="failed" why={sentence(problem.why)} onRetry={() => void retry()} retrying={trying} />
						)
					) : (
						<>
							{waiting && <Late key={id} />}
							{entry && (
								<div className={styles.shown} inert={waiting}>
									<EntryView
										entry={entry}
										project={rows?.find((row) => row.id === entry.id)?.project ?? entry.project}
										links={links}
										heading={heading}
										draft={mine.answer ?? startOf(entry)}
										onDraftChange={(answer) => write({ answer })}
										rating={open.rating === undefined ? entry.summary_rating : open.rating}
										ratingFailure={open.ratingFailure}
										onRate={rate}
										folded={open.folded}
										onFoldedChange={(folded) => patch({ folded })}
										act={open.act}
										justSent={open.justSent}
										onAnswer={(given) => void answer(given)}
										onSendAgain={() => {
											const { value, comment } = entry.answer!
											const fields: Fields = [value].flat().map((one) => ['value', one])
											void sendAndStay('send-again', 'answer', comment ? [...fields, ['comment', comment]] : fields)
										}}
										onDismiss={() => void dismiss()}
										onImprove={() => void sendAndStay('improve', 'improve')}
										onClarify={(kind) => void sendAndStay(kind, 'followup', [['clarify', kind]])}
										onOpen={(dialog) => patch({ dialog })}
										onImage={(image) => patch({ viewed: { is: 'image', image } })}
										onText={(file) => void viewFile(file)}
										onFrameUse={() => patch({ inFrame: true })}
									/>
								</div>
							)}
						</>
					)}
				</main>
			</div>
			{pane.as === 'drawer' && side}

			{dialog === 'follow-up' && entry && (
				<WriteDialog
					title="Ask follow up"
					hint={[
						entry.follow_up_agent ? `${entry.follow_up_agent} answers on its next run.` : 'The agent’s reply shows on this page.',
						entry.kind === 'ask' && entry.state === 'open' && 'The question stays open.',
					]
						.filter(Boolean)
						.join(' ')}
					label="Follow-up message"
					placeholder="Message the agent"
					submit="Send"
					missing="Write your message, then send it."
					text={mine.followUp ?? ''}
					onTextChange={(followUp) => write({ followUp })}
					onSend={async (text) => {
						if (await sendAndStay('follow-up', 'followup', [['text', text]])) write({ followUp: undefined })
					}}
					onClose={() => patch({ dialog: null })}
					sending={sending === 'follow-up'}
					failure={failure('follow-up')}
				/>
			)}
			{dialog === 'improve' && (
				<WriteDialog
					title="Improve with feedback"
					hint="Tell the crafter what is unclear, missing, or too wordy. It will rewrite this entry."
					label="Improve feedback"
					placeholder="What is wrong or hard to follow?"
					submit="Improve"
					missing="Write what to improve, then send it."
					text={mine.improve ?? ''}
					onTextChange={(improve) => write({ improve })}
					onSend={async (text) => {
						if (await sendAndStay('improve-with', 'improve', [['feedback', text]])) write({ improve: undefined })
					}}
					onClose={() => patch({ dialog: null })}
					sending={sending === 'improve-with'}
					failure={failure('improve-with')}
				/>
			)}
			{dialog === 'review' && entry && (
				<ReviewDialog
					review={mine.review ?? reviewOf(entry)}
					onReviewChange={(review) => write({ review })}
					onSave={async () => {
						const { verdict, note, tags } = mine.review ?? reviewOf(entry)
						const fields: Fields = [['verdict', verdict ?? ''], ['note', note], ...tags.map((tag): Fields[number] => ['tag', tag])]
						if (await sendAndStay('review', 'review', fields)) write({ review: undefined })
					}}
					onClose={() => patch({ dialog: null })}
					saving={sending === 'review'}
					failure={failure('review')}
				/>
			)}
			{viewed?.is === 'image' && <ImageViewer image={viewed.image} onClose={() => patch({ viewed: null })} />}
			{viewed?.is === 'text' && <TextViewer {...viewed} onClose={() => patch({ viewed: null })} />}
			{stale && !waiting && !missing && <StaleToast onReload={catchUp} raised={entry?.can.answer} />}
		</>
	)
}

// An entry that comes at once needs no word about waiting. One that is late does.
function Late() {
	const [late, setLate] = useState(false)
	useEffect(() => {
		const timer = setTimeout(() => setLate(true), 200)
		return () => clearTimeout(timer)
	}, [])
	return late ? (
		<div className={styles.late}>
			<EntryLoading />
		</div>
	) : null
}
