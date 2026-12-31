import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fireEvent, fn, userEvent, waitFor, within } from 'storybook/test'
import { longSummary } from '../stories/madeUpEntry'
import { after, change, delivered, feed, held, madeUpInbox, never, question, report, rows, sharedBlocker, undelivered, unreachable, withPage, withPictures, type MadeUpInbox } from '../stories/madeUpInbox'
import { placeAt } from './address'
import { EntryPage, type EntryPageProps } from './EntryPage'
import type { EntryJson } from './json'
import { Refused } from './server'

const base = 'http://inbox.example'
const at = (id: string) => placeAt(new URL(`/e/${id}`, base))!

// The page goes where it says it goes, as in the app.
function Kept({ place: first, onGo, ...props }: EntryPageProps) {
	const [place, setPlace] = useState(first)
	function go(...way: Parameters<EntryPageProps['onGo']>) {
		onGo(...way)
		const next = placeAt(new URL(way[0], base))
		if (next) setPlace(next)
	}
	return (
		<div
			onClick={(event) => {
				const link = (event.target as Element).closest('a')
				if (!link || link.target) return
				const next = placeAt(new URL(link.getAttribute('href') ?? '', base))
				if (!next || next.base !== place.base) return
				event.preventDefault()
				go(link.getAttribute('href')!)
			}}
		>
			<EntryPage {...props} place={place} onGo={go} />
		</div>
	)
}

// Each story opens the list the way a first visit does.
const meta = {
	component: EntryPage,
	parameters: { isPage: true },
	beforeEach: () => {
		localStorage.removeItem('inbox-pane')
		localStorage.removeItem('inbox-pane-w')
	},
	render: (args) => <Kept {...args} />,
	args: { place: at(question.id), onGo: fn(), server: madeUpInbox(question) },
} satisfies Meta<typeof EntryPage>

export default meta
type Story = StoryObj<typeof meta>
type Canvas = Parameters<NonNullable<Story['play']>>[0]['canvas']

const shows = (canvas: Canvas, entry = question) => canvas.findByRole('heading', { level: 1, name: new RegExp(entry.title.replace(/[?()]/g, '\\$&')) })
const inboxOf = (args: { server?: unknown }) => args.server as MadeUpInbox

export const Question: Story = {
	args: { server: madeUpInbox(question) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		await userEvent.click(canvas.getByRole('radio', { name: /Skip the rows/ }))
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		// The next one takes its place, and is read from its title.
		await waitFor(() => expect(args.onGo).toHaveBeenCalledWith(`/e/${after.id}`))
		await expect(inboxOf(args).post).toHaveBeenCalledWith(question.id, 'answer', [['value', 'skip']])
		await waitFor(async () => expect(await shows(canvas, after)).toHaveFocus())
		await expect(document.title).toBe(after.title)
	},
}

export const Report: Story = {
	args: { place: at(report.id), server: madeUpInbox(report) },
	play: async ({ canvas, args }) => {
		await shows(canvas, report)
		await waitFor(() => expect(inboxOf(args).post).toHaveBeenCalledWith(report.id, 'read'))
		await expect(inboxOf(args).post).toHaveBeenCalledOnce()
		await expect(canvas.queryByRole('button', { name: 'Send answer' })).toBeNull()
	},
}

export const OnItsWay: Story = {
	args: { server: madeUpInbox(question, { entry: never, feed: never }) },
	play: async ({ canvas }) => void (await within(await canvas.findByRole('main')).findByRole('status')),
}

export const DidNotLoad: Story = {
	args: { server: madeUpInbox(question, { entry: fn(async () => Promise.reject(new TypeError('Failed to fetch'))), feed: async () => Promise.reject(new TypeError()) }) },
	play: async ({ canvas, args }) => {
		await userEvent.click(await within(canvas.getByRole('main')).findByRole('button', { name: 'Try again' }))
		await waitFor(() => expect(inboxOf(args).entry).toHaveBeenCalledTimes(2))
	},
}

export const NoSuchEntry: Story = {
	args: { server: madeUpInbox(question, { entry: async () => Promise.reject(new Refused(404, 'no such entry')) }) },
	play: async ({ canvas }) => void (await canvas.findByRole('heading', { level: 1 })),
}

export const Held: Story = {
	args: { server: madeUpInbox(held) },
	play: async ({ canvas }) => {
		await shows(canvas)
		await expect(canvas.getByRole('button', { name: 'Send answer' })).toBeDisabled()
	},
}

// It says so under the title, and there is one thing left to do.
export const CannotBeAnswered: Story = {
	args: { server: madeUpInbox(unreachable) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		for (const name of ['Send answer', 'Improve', 'Ask follow up', 'More info', 'Simplify']) await expect(canvas.queryByRole('button', { name })).toBeNull()
		await userEvent.click(canvas.getByRole('button', { name: 'Dismiss' }))
		await expect(inboxOf(args).post).toHaveBeenCalledWith(question.id, 'dismiss', [])
		await waitFor(() => expect(args.onGo).toHaveBeenCalledWith(`/e/${after.id}`))
	},
}

export const NotDelivered: Story = {
	args: { server: madeUpInbox(undelivered) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		const { post, becomes } = inboxOf(args)
		becomes({ ...delivered, state: 'answered', answer: { ...delivered.answer!, delivery: { is: 'sent', now: true } } })
		await userEvent.click(canvas.getByRole('button', { name: 'Send again' }))
		await expect(post).toHaveBeenCalledWith(question.id, 'answer', [['value', 'skip'], ['comment', 'Say how many in the log.']])
		// He stays, and sees where it is now.
		await waitFor(() => expect(canvas.queryByRole('button', { name: 'Send again' })).toBeNull())
		await expect(args.onGo).not.toHaveBeenCalled()
	},
}

export const NotDeliveredYet: Story = { args: { server: madeUpInbox(undelivered) }, play: async ({ canvas }) => void (await shows(canvas)) }

export const Delivered: Story = { args: { server: madeUpInbox(delivered) }, play: async ({ canvas }) => void (await shows(canvas)) }

export const VeryLongSummary: Story = { args: { server: madeUpInbox({ ...question, summary_html: longSummary }) }, play: async ({ canvas }) => void (await shows(canvas)) }

export const Pictures: Story = {
	args: { server: madeUpInbox(withPictures) },
	play: async ({ canvas }) => {
		await shows(canvas)
		await userEvent.click(canvas.getByRole('link', { name: /import\.log/, description: '' }))
		const viewer = await canvas.findByRole('dialog', { name: /import\.log/ })
		await within(viewer).findByText(/stopped at row 812/)
		await userEvent.click(within(viewer).getByRole('button', { name: 'Close' }))
		await expect(canvas.queryByRole('dialog')).toBeNull()
	},
}

export const AgentsPage: Story = {
	args: { server: madeUpInbox(withPage) },
	play: async ({ canvas }) => void (await shows(canvas)),
}

export const ChangeToReview: Story = {
	args: { server: madeUpInbox(change) },
	play: async ({ canvas, args }) => {
		await shows(canvas, change)
		// A comment on a line is reason enough: it needs no note.
		await userEvent.click(canvas.getByRole('button', { name: 'Request changes' }))
		await expect(inboxOf(args).post).toHaveBeenCalledWith(question.id, 'answer', [['value', 'revise']])
	},
}

export const SharedBlocker: Story = { args: { server: madeUpInbox(sharedBlocker) }, play: async ({ canvas }) => void (await shows(canvas)) }

// A newer page waits while he has something written, and he keeps it when he takes the newer one.
export const NewerWhileHeWrites: Story = {
	args: { server: madeUpInbox(question) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		await userEvent.type(canvas.getByRole('textbox'), 'Not on Mondays')
		inboxOf(args).becomes({ ...question, title: 'Which rows should the import skip?' })
		await userEvent.click(await canvas.findByRole('button', { name: 'Reload' }))
		await shows(canvas, { ...question, title: 'Which rows should the import skip?' })
		await expect(canvas.getByRole('textbox')).toHaveValue('Not on Mondays')
	},
}

export const NewerWhileHeReads: Story = {
	args: { server: madeUpInbox(question) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		inboxOf(args).becomes({ ...question, title: 'Which rows should the import skip?' })
		await shows(canvas, { ...question, title: 'Which rows should the import skip?' })
		await expect(canvas.queryByRole('button', { name: 'Reload' })).toBeNull()
	},
}

// The Inbox tells everyone that the entry changed, him too, while the page is already asking for it.
export const HisOwnChangeWhileHeWrites: Story = {
	args: { server: madeUpInbox(question) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		const { becomes, entry, post } = inboxOf(args)
		await userEvent.type(canvas.getByRole('textbox'), 'Skip them')
		const improving: EntryJson = { ...question, improve: { status: 'running', round: 1, error: null } }
		;(entry as ReturnType<typeof fn>).mockImplementation(() => new Promise((give) => setTimeout(() => give(improving), 400)))
		;(post as ReturnType<typeof fn>).mockImplementationOnce(async () => {
			becomes(improving)
			return {}
		})
		await userEvent.click(canvas.getByRole('button', { name: 'Improve' }))
		await canvas.findByText(/Improving… \(round 1\)/, undefined, { timeout: 3000 })
		await expect(canvas.queryByRole('button', { name: 'Reload' })).toBeNull()
		await expect(canvas.getByRole('textbox')).toHaveValue('Skip them')
	},
}

export const SessionGoneWhileHeWrites: Story = {
	args: { server: madeUpInbox(question) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		const { becomes, post } = inboxOf(args)
		await userEvent.type(canvas.getByRole('textbox'), 'Skip them')
		;(post as ReturnType<typeof fn>).mockImplementationOnce(async () => {
			becomes(unreachable)
			throw new Refused(409, 'the session that asked is gone')
		})
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		await canvas.findByRole('button', { name: 'Dismiss' })
		await expect(canvas.queryByRole('button', { name: 'Send answer' })).toBeNull()
		await expect(canvas.getByText(/It was not sent: the session that asked is gone/)).toBeVisible()
	},
}

export const DeletedWhileOpen: Story = {
	args: { server: madeUpInbox(question) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		inboxOf(args).becomes(null)
		await waitFor(() => expect(canvas.queryByRole('button', { name: 'Send answer' })).toBeNull())
		await expect(canvas.getByRole('heading', { level: 1 })).toBeVisible()
	},
}

export const SentWithNoNetwork: Story = {
	args: { server: madeUpInbox(question, { post: fn(async () => Promise.reject(new TypeError('Failed to fetch'))) }) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		await userEvent.type(canvas.getByRole('textbox'), 'Not on Mondays')
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		await canvas.findByText('It was not sent: the Inbox did not reply. Try again.')
		await expect(canvas.getByRole('textbox')).toHaveValue('Not on Mondays')
		await expect(canvas.getByRole('button', { name: 'Send answer' })).toBeEnabled()
		await expect(args.onGo).not.toHaveBeenCalled()
	},
}

export const ListDidNotLoad: Story = {
	args: { server: madeUpInbox(question, { feed: fn(async () => Promise.reject(new TypeError('Failed to fetch'))) }) },
	play: async ({ canvas }) => {
		await shows(canvas)
		// The answer still gets there; the list is only beside it.
		await expect(canvas.getByRole('button', { name: 'Send answer' })).toBeEnabled()
	},
}

// The list comes after he has already answered: it still leads to the next one.
export const FasterThanTheList: Story = {
	args: {
		server: madeUpInbox(question, {
			feed: fn(async () => {
				await new Promise((resolve) => setTimeout(resolve, 400))
				return feed(rows(question))
			}),
		}),
	},
	play: async ({ canvas, args }) => {
		await shows(canvas)
		await userEvent.click(canvas.getByRole('radio', { name: /Skip the rows/ }))
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		await waitFor(() => expect(args.onGo).toHaveBeenCalledWith(`/e/${after.id}`))
	},
}

export const FollowUp: Story = {
	args: { server: madeUpInbox(question) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		await userEvent.click(canvas.getByRole('button', { name: 'Ask follow up' }))
		const dialog = canvas.getByRole('dialog', { name: 'Ask follow up' })
		await userEvent.type(within(dialog).getByRole('textbox'), 'And on Sundays?')
		await fireEvent(dialog, new Event('cancel', { cancelable: true }))
		await expect(canvas.queryByRole('dialog')).toBeNull()
		// What he wrote is there when he comes back to it.
		await userEvent.click(canvas.getByRole('button', { name: 'Ask follow up' }))
		await expect(within(canvas.getByRole('dialog')).getByRole('textbox')).toHaveValue('And on Sundays?')
		await userEvent.click(within(canvas.getByRole('dialog')).getByRole('button', { name: 'Send' }))
		await expect(inboxOf(args).post).toHaveBeenCalledWith(question.id, 'followup', [['text', 'And on Sundays?']])
		await waitFor(() => expect(canvas.queryByRole('dialog')).toBeNull())
	},
}

export const Keys: Story = {
	args: { server: madeUpInbox(question) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		await waitFor(() => expect(canvas.getByRole('link', { name: /Next/ })).toHaveAttribute('href', `/e/${after.id}`))
		// A letter he writes is only a letter.
		await userEvent.type(canvas.getByRole('textbox'), 'jkel')
		await expect(args.onGo).not.toHaveBeenCalled()
		canvas.getByRole('textbox').blur()
		// A key he keeps down does not run through the entries.
		await fireEvent.keyDown(document.body, { key: 'j', repeat: true })
		await expect(args.onGo).not.toHaveBeenCalled()
		const listed = Boolean(canvas.queryByRole('navigation', { name: 'Inbox entries' }))
		await userEvent.keyboard('l')
		await expect(Boolean(canvas.queryByRole('navigation', { name: 'Inbox entries' }))).toBe(!listed)
		await userEvent.keyboard('l')
		await userEvent.keyboard('k')
		await expect(args.onGo).toHaveBeenLastCalledWith('/')
		await userEvent.keyboard('j')
		await expect(args.onGo).toHaveBeenLastCalledWith(`/e/${after.id}`)
		await shows(canvas, after)
	},
}

export const OldId: Story = {
	args: { place: at('wx-old'), server: madeUpInbox(question) },
	play: async ({ canvas, args }) => {
		await shows(canvas)
		// Back does not lead to the old id.
		await waitFor(() => expect(args.onGo).toHaveBeenCalledWith(`/e/${question.id}`, true))
	},
}

export const LastOfItsList: Story = {
	args: { server: madeUpInbox(question, { feed: async () => feed([]) }) },
	play: async ({ canvas }) => {
		await shows(canvas)
		await expect(await canvas.findByRole('link', { name: /Finish/ })).toHaveAttribute('href', '/')
	},
}

const unlistedReport: EntryJson = { ...report, id: 'bk-r99', title: 'Later report', state: 'unread', state_text: 'Unread' }
const firstReadReport: EntryJson = {
	...report,
	id: 'wx-r1',
	state: 'read',
	state_text: 'Read',
	related: { label: 'On this topic', entries: [{ id: unlistedReport.id, title: unlistedReport.title, state: 'unread', state_text: 'Unread', created: report.created }] },
}

export const JumpToUnlistedReport: Story = {
	args: {
		place: at(firstReadReport.id),
		server: madeUpInbox(firstReadReport, {
			entry: fn(async (id) => (id === unlistedReport.id ? unlistedReport : firstReadReport)),
		}),
	},
	play: async ({ canvas, args }) => {
		const server = inboxOf(args)
		await shows(canvas, firstReadReport)
		await waitFor(() => expect(server.feed).toHaveBeenCalledTimes(1))
		let release!: () => void
		const gate = new Promise<void>((resolve) => {
			release = resolve
		})
		;(server.feed as ReturnType<typeof fn>).mockImplementationOnce(async () => {
			await gate
			return feed([...rows(firstReadReport), ...rows(unlistedReport)], 'updates')
		})
		await userEvent.click(canvas.getByRole('link', { name: /Later report/ }))
		await shows(canvas, unlistedReport)
		await waitFor(() => expect(server.feed).toHaveBeenCalledWith(expect.anything(), [unlistedReport.id]))
		await expect(server.post).not.toHaveBeenCalled()
		release()
		await waitFor(() => expect(server.post).toHaveBeenCalledWith(unlistedReport.id, 'read'))
	},
}

export const ProjectPickWithNoNetwork: Story = {
	args: { server: madeUpInbox(question, { remember: fn(async () => Promise.reject(new TypeError('Failed to fetch'))) }) },
	play: async ({ canvas, args }) => {
		const server = inboxOf(args)
		await shows(canvas)
		await waitFor(() => expect(server.feed).toHaveBeenCalledTimes(1))
		if (window.innerWidth < 480) return
		await userEvent.selectOptions(canvas.getByRole('combobox', { name: 'Project' }), 'weather')
		await waitFor(() => expect(server.remember).toHaveBeenCalledWith(question.id, { project: 'weather' }))
		await waitFor(() => expect(server.feed).toHaveBeenCalledTimes(2))
	},
}
