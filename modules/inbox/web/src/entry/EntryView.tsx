import type { ReactNode, Ref } from 'react'
import { AgentFrame } from '../components/AgentFrame'
import { AnsweredCard } from '../components/AnsweredCard'
import { AnswerForm } from '../components/AnswerForm'
import type { Answer, Draft } from '../components/answer'
import { AskMore } from '../components/AskMore'
import { CannotAnswer } from '../components/CannotAnswer'
import { ChangeHeader } from '../components/ChangeHeader'
import { ChangeTabs } from '../components/ChangeTabs'
import { EntryHeader } from '../components/EntryHeader'
import { FilesShown } from '../components/FilesShown'
import { Fold } from '../components/Fold'
import { ImproveButton } from '../components/ImproveButton'
import { LinkRow } from '../components/LinkRow'
import { Markdown, type FileLink } from '../components/Markdown'
import { Notice } from '../components/Notice'
import { RelatedEntries } from '../components/RelatedEntries'
import { savedReview } from '../components/review'
import { SharedBlocker } from '../components/SharedBlocker'
import { Summary, type Rating } from '../components/Summary'
import { Thread } from '../components/Thread'
import { TopicPath } from '../components/TopicPath'
import type { Links } from './address'
import styles from './EntryView.module.css'
import type { EntryJson, ProjectJson } from './json'
import { answeredOf, blockerOf, canImprove, controlOf, headerOf, isDead, lineComments, messagesOf, relatedOf, reviewOf } from './shown'
import type { Act, DialogName, Doing } from './useOpenEntry'

export type EntryViewProps = {
	entry: EntryJson
	// As the list beside it draws it, where two projects can share a first letter.
	project: ProjectJson
	links: Links
	heading?: Ref<HTMLHeadingElement>
	draft: Draft
	onDraftChange: (draft: Draft) => void
	rating: Rating | null
	ratingFailure?: string
	onRate: (rating: Rating | null) => void
	folded: boolean
	onFoldedChange: (folded: boolean) => void
	act: Act | null
	justSent?: boolean
	onAnswer: (answer: Answer) => void
	onSendAgain: () => void
	onDismiss: () => void
	onImprove: () => void
	onClarify: (kind: 'more' | 'simpler') => void
	onOpen: (dialog: DialogName) => void
	onImage: (image: FileLink) => void
	onText: (file: FileLink) => void
	// He is using the agent's page.
	onFrameUse: () => void
}

const rewriting = ['starting', 'running', 'waiting']

// One entry, from its title to what else is on its topic.
export function EntryView({
	entry, project, links, heading, draft, onDraftChange, rating, ratingFailure, onRate, folded, onFoldedChange, act, justSent,
	onAnswer, onSendAgain, onDismiss, onImprove, onClarify, onOpen, onImage, onText, onFrameUse,
}: EntryViewProps) {
	const { can, change, frame, fold, improve, trouble } = entry
	const question = entry.kind === 'ask'
	const dead = isDead(entry)
	const asking = question && entry.state === 'open' && !dead && entry.control !== null
	const control = entry.control && controlOf(entry.control)
	const answered = answeredOf(entry, links)
	const blocker = blockerOf(entry, links)
	const review = savedReview(reviewOf(entry))
	const files = { onImage, onText }

	// The failure of something he did, where he did it. What has no place of its own is said at the top.
	const doing = act && !act.failure && !act.done ? act.is : undefined
	const failed = (...acts: Doing[]) => (act && acts.includes(act.is) ? act.failure : undefined)
	const dismissHere = dead || entry.state === 'undelivered'
	const lost = failed('improve') ?? (dismissHere ? undefined : failed('dismiss')) ?? (asking ? undefined : failed('answer'))

	const summary = entry.summary_html && <Summary html={entry.summary_html} rating={rating} onRate={onRate} failure={ratingFailure} {...files} />
	const digest = entry.digest_html && <Markdown html={entry.digest_html} {...files} />
	const more = fold && (
		<Fold label={fold.label} context={fold.context_html} detail={fold.detail_html} open={!folded} onOpenChange={(open) => onFoldedChange(!open)} {...files} />
	)
	const shown = (
		<>
			{frame && (
				<AgentFrame
					{...frame}
					note={asking ? (frame.choices ? 'Click a choice in the picture to pick it below. Nothing is sent until you send the answer.' : 'Answer below.') : undefined}
					onChoice={(id) => {
						if (!asking || trouble) return
						const picks = control?.type === 'multi' ? (draft.picks.includes(id) ? draft.picks.filter((pick) => pick !== id) : [...draft.picks, id]) : [id]
						onDraftChange({ ...draft, picks })
					}}
					onImage={onImage}
					onText={(name) => onText({ name, url: `/e/${encodeURIComponent(entry.id)}/a/${encodeURIComponent(name)}` })}
					onUse={onFrameUse}
				/>
			)}
			{entry.files.length > 0 && <FilesShown files={entry.files.map(({ provider, ...file }) => ({ ...file, provider: provider ?? undefined }))} {...files} />}
		</>
	)

	const askMore = can.follow_up && !dead && (
		<AskMore
			onMoreInfo={asking ? () => onClarify('more') : undefined}
			onSimplify={asking ? () => onClarify('simpler') : undefined}
			onFollowUp={() => onOpen('follow-up')}
			asking={doing === 'more' || doing === 'simpler' ? doing : undefined}
			failure={failed('more', 'simpler')}
		/>
	)

	return (
		<div className={styles.entry}>
			<Part>
				<EntryHeader
					{...headerOf(entry, project)}
					heading={heading}
					action={
						canImprove(entry) && (
							<ImproveButton
								running={doing === 'improve' || (improve !== null && rewriting.includes(improve.status))}
								onImprove={onImprove}
								onImproveWith={() => onOpen('improve')}
								onReview={() => onOpen('review')}
							/>
						)
					}
				/>
				{dead && <CannotAnswer onDismiss={onDismiss} dismissing={doing === 'dismiss'} failure={failed('dismiss')} />}
				{(entry.links.length > 0 || entry.source_text) && <LinkRow links={entry.links} about={entry.source_text} />}
				{entry.topic_path.length > 0 && <TopicPath topics={entry.topic_path.map(({ title }) => title)} />}
				{review && (
					<p className={styles.review} lang="pt-BR">
						{review}
					</p>
				)}
				{lost && <Notice tone="red">{lost}</Notice>}
				<div role="status">
					{improve && rewriting.includes(improve.status) && (
						<Notice tone="blue" busy>
							<span>
								Improving… (round {improve.round}){improve.status === 'waiting' && ' — waiting for the original session to reply.'}
							</span>
						</Notice>
					)}
				</div>
				{improve?.status === 'failed' && (
					<Notice tone="red">
						Improve failed (round {improve.round}): {improve.error}
					</Notice>
				)}
			</Part>

			{change && (
				<Part>
					<ChangeTabs
						current="entry"
						hrefs={{ entry: links.entry(entry.id), commits: links.commits(entry.id), changes: links.changes(entry.id) }}
						commits={change.size?.commits}
						files={change.size?.files}
					/>
					<ChangeHeader
						item={change.item}
						branch={change.branch}
						target={change.target}
						worktree={change.worktree && { path: change.worktree.path, openUrl: change.worktree.open_url, editor: change.worktree.editor }}
						size={change.size}
						gone={change.gone}
					/>
				</Part>
			)}

			{summary}
			{/* A question's material comes before what it is about to be answered with. A report shows first. */}
			{question && digest}
			{question && more}
			{shown}
			{!question && digest}
			{!question && more}

			{answered && (
				<AnsweredCard
					{...answered}
					onSendAgain={question && entry.state === 'undelivered' ? onSendAgain : undefined}
					onDismiss={can.dismiss ? onDismiss : undefined}
					doing={doing === 'send-again' || doing === 'dismiss' ? doing : undefined}
					failure={failed('send-again', 'dismiss')}
					justSent={justSent}
				/>
			)}

			{asking && control && (
				<Part>
					{blocker && <SharedBlocker {...blocker} />}
					<AnswerForm
						key={entry.id}
						question={entry.title}
						control={control}
						draft={draft}
						onDraftChange={onDraftChange}
						onAnswer={onAnswer}
						sending={act?.is === 'answer' && !act.failure ? act.answer : undefined}
						failure={failed('answer')}
						locked={trouble?.is === 'held' ? `This session is out of tokens. You can answer ${trouble.until ? `at ~${trouble.until}` : 'later'}.` : undefined}
						lineComments={change ? lineComments(entry, change.drafts, links) : undefined}
					/>
					{askMore}
				</Part>
			)}

			{entry.followup_held && (
				<Notice tone="amber">
					The session held the last follow-up (often because its permission mode differs), so no more nudges will be sent. Give it in that session’s chat (or tell the session to run{' '}
					<code>agt inbox get {entry.id}</code>).
				</Notice>
			)}
			{!asking && askMore}
			{entry.thread.length > 0 && <Thread messages={messagesOf(entry.thread)} {...files} />}
			{entry.related.entries.length > 0 && <RelatedEntries label={entry.related.label} entries={relatedOf(entry.related.entries, links)} />}
		</div>
	)
}

// Things that belong together, nearer to each other than to the rest.
function Part({ children }: { children: ReactNode }) {
	return <div className={styles.part}>{children}</div>
}
