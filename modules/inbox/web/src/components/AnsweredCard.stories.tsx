import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fn, userEvent } from 'storybook/test'
import { AnsweredCard, type AnsweredCardProps, type Delivery } from './AnsweredCard'

const meta = {
	component: AnsweredCard,
	args: {
		lines: ['Skip the rows it already has'],
		delivery: { is: 'sent' },
		from: 'Telegram',
		when: '06:20',
		at: '2026-12-30T06:20:00-03:00',
	},
} satisfies Meta<typeof AnsweredCard>

export default meta
type Story = StoryObj<typeof meta>

export const Sent: Story = {}

export const Delivering: Story = { args: { delivery: { is: 'sent', now: true } } }

export const Saved: Story = { args: { delivery: { is: 'saved', for: 'nightly-import' }, from: 'the web' } }

export const Delivered: Story = {
	args: { delivery: { is: 'delivered' }, comment: 'Log how many it skipped.', onSendAgain: fn(), onDismiss: fn() },
	play: async ({ canvas }) => {
		await expect(canvas.queryByRole('button')).toBeNull()
	},
}

export const DeliveredToAResumedSession: Story = { args: { delivery: { is: 'delivered', resumed: true } } }

export const Held: Story = {
	args: { delivery: { is: 'held', command: 'agt inbox get wx-q31' }, onSendAgain: fn(), onDismiss: fn() },
	play: async ({ canvas }) => {
		await expect(canvas.queryByRole('button', { name: 'Send again' })).toBeNull()
		await expect(canvas.getByRole('button', { name: 'Dismiss' })).toBeVisible()
	},
}

export const NotDelivered: Story = {
	args: { delivery: { is: 'failed' }, comment: 'Log how many it skipped.', onSendAgain: fn(), onDismiss: fn() },
}

export const SendingAgain: Story = {
	args: { ...NotDelivered.args, doing: 'send-again' },
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Sending…' }))
		await userEvent.click(canvas.getByRole('button', { name: 'Dismiss' }))
		await expect(args.onSendAgain).not.toHaveBeenCalled()
		await expect(args.onDismiss).not.toHaveBeenCalled()
	},
}

export const Dismissing: Story = { args: { ...NotDelivered.args, doing: 'dismiss' } }

export const NotSentAgain: Story = { args: { ...NotDelivered.args, failure: 'It was not sent again: the Inbox did not reply. Try again.' } }

export const Several: Story = { args: { lines: ['North harbour', 'Old railway bridge'], comment: 'The lake shore one after it reports again.', delivery: { is: 'delivered' } } }

export const WithLineComments: Story = {
	args: {
		lines: ['Request changes'],
		lineComments: [
			{ id: '1', place: 'src/import.py:12–14', text: 'Count these before they are skipped.' },
			{ id: '2', place: 'src/import.py:41', text: 'This name says “duplicate”; the log says “repeated”.' },
		],
		delivery: { is: 'delivered' },
	},
}

export const LongWords: Story = {
	args: {
		...NotDelivered.args,
		lines: ['Import everything again from the first day, in a second table, and swap the two when cooperative-weather-station-network/imports/2026-12-14T03:00:00-nightly-readings.partial.json is in both'],
		comment:
			'Do it at night, when nobody is looking at the charts.\n\nBefore the swap, count the readings of each station in both tables. If one is missing more than ten, stop and ask me again, with the list of the stations and the days.\n\nWhen it is done, write the two counts here:\ncooperative-weather-station-network/imports/2026-12-14T03:00:00-counts-by-station-and-day.csv',
	},
}

// The page changes the delivery as the news comes in.
function Live({ news, ...props }: AnsweredCardProps & { news: Delivery[] }) {
	const [seen, setSeen] = useState(0)
	return (
		<>
			<AnsweredCard {...props} delivery={news[seen]} onSendAgain={() => setSeen(1)} onDismiss={() => {}} />
			<p>
				<button type="button" onClick={() => setSeen((now) => Math.min(now + 1, news.length - 1))}>
					Next news from the session
				</button>
			</p>
		</>
	)
}

// Press the button under the card to see the second tick drawn.
export const Lands: Story = {
	render: (args) => <Live {...args} news={[{ is: 'sent' }, { is: 'delivered' }]} />,
	play: async ({ canvas }) => {
		const card = canvas.getByRole('region', { name: 'Your answer' })
		await expect(card).not.toHaveAttribute('data-landed')
		await userEvent.click(canvas.getByRole('button', { name: 'Next news from the session' }))
		await expect(canvas.getByRole('status')).toHaveTextContent('Delivered to the session')
		await expect(card).toHaveAttribute('data-landed')
		// The colours are checked once it is still.
		await Promise.all(card.getAnimations({ subtree: true }).map((animation) => animation.finished))
	},
}

// Send again goes away once it worked. The card takes the focus, so the keyboard is not sent back to the top.
export const KeyboardSendAgain: Story = {
	render: (args) => <Live {...args} news={[{ is: 'failed' }, { is: 'sent', now: true }]} />,
	play: async ({ canvas }) => {
		await userEvent.tab()
		await expect(canvas.getByRole('button', { name: 'Send again' })).toHaveFocus()
		await userEvent.keyboard('{Enter}')
		await expect(canvas.getByRole('status')).toHaveTextContent('Delivering to the session')
		await expect(canvas.queryByRole('button', { name: 'Send again' })).toBeNull()
		await expect(canvas.getByRole('region', { name: 'Your answer' })).toHaveFocus()
	},
}

// Right after the form: the card has the focus the Send button had.
export const JustSent: Story = {
	args: { justSent: true, from: 'the web' },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('region', { name: 'Your answer' })).toHaveFocus()
	},
}
