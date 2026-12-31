import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fn, userEvent, within } from 'storybook/test'
import { followUps, importReport, nightlyImport, outOfPrint, paperSupplier, queueOrder, stationNames, toAnswer } from '../stories/madeUp'
import { FeedRow, type FeedRowProps } from './FeedRow'

const meta = {
	component: FeedRow,
	args: { ...nightlyImport, onSelectedChange: fn() },
	decorators: [
		(Story) => (
			<ul style={{ margin: '0 calc(-1 * var(--gutter))', padding: 0 }}>
				<Story />
			</ul>
		),
	],
} satisfies Meta<typeof FeedRow>

export default meta
type Story = StoryObj<typeof meta>

function List({ rows }: { rows: FeedRowProps[] }) {
	const [picked, setPicked] = useState<string[]>([])
	return rows.map((row) => (
		<FeedRow
			key={row.id}
			{...row}
			selected={picked.includes(row.id)}
			onSelectedChange={(on) => setPicked((ids) => (on ? [...ids, row.id] : ids.filter((id) => id !== row.id)))}
		/>
	))
}

export const Open: Story = {}

// To answer: every row is a question, so no row says so.
export const ToAnswer: Story = { render: () => <List rows={toAnswer} /> }

export const NothingSuggested: Story = { args: { ...stationNames, onSelectedChange: fn() } }

export const Urgent: Story = { args: { urgent: true } }

export const Held: Story = { args: { trouble: { is: 'held', until: '14:30' } } }

export const NotDelivered: Story = { args: { ...queueOrder, onSelectedChange: fn() } }

// Between two that can be answered, to see how far it stands back.
export const CannotBeAnswered: Story = {
	render: () => <List rows={[followUps, paperSupplier, outOfPrint]} />,
	play: async ({ canvas }) => {
		// Seen, it is grey and has no suggestion. Heard, it says so.
		await expect(canvas.getByRole('link', { name: `Can’t be answered: ${paperSupplier.title}` })).toBeVisible()
		await expect(canvas.queryByText('Northern Mills')).toBeNull()
	},
}

export const Answered: Story = { args: { suggested: undefined, answer: 'Skip the rows it already has' } }

export const OpenedBesideTheList: Story = {
	render: () => <List rows={[outOfPrint, { ...nightlyImport, current: true }, followUps]} />,
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('link', { current: 'page' })).toHaveTextContent(nightlyImport.title)
	},
}

export const Selected: Story = { args: { selected: true } }

export const UnreadReport: Story = { args: { ...importReport, item: undefined, onSelectedChange: fn() } }

export const ReadReport: Story = { args: { ...importReport, item: undefined, unread: false, onSelectedChange: fn() } }

// Done holds both kinds, so each row says which it is.
export const Mixed: Story = {
	render: () => (
		<List
			rows={[
				{ ...importReport, unread: false, mixed: true },
				{ ...outOfPrint, suggested: undefined, answer: 'Show them, marked', mixed: true },
				{ ...paperSupplier, mixed: true },
			]}
		/>
	),
	play: async ({ canvas }) => {
		await expect(canvas.getAllByRole('img', { name: 'Question' })).toHaveLength(2)
		await expect(canvas.getByRole('img', { name: 'Report' })).toBeVisible()
	},
}

export const NotPickable: Story = { args: { onSelectedChange: undefined } }

export const LongWords: Story = {
	args: {
		urgent: true,
		trouble: { is: 'held', until: '14:30' },
		title: 'Should the cooperative-weather-station-registration-confirmation-message keep the old wording for the stations that joined before the move, or change for everyone at once?',
		project: { name: 'cooperative-weather-station-network', initials: 'Co' },
		item: '1140',
		session: { name: 'catalogue-and-translations-reviewer', mode: 'autopilot', harness: 'agy', href: '#session' },
		suggested: 'Change it for everyone at once, and tell the older stations by e-mail a week before it happens',
		when: 'Nov 22, 2025',
	},
}

export const Emoji: Story = { args: { project: { name: 'weather-app', initials: 'W', emoji: '⛅' } } }

// Tab goes through the parts in the order they are read, and each does one thing.
export const Keyboard: Story = {
	play: async ({ canvas, args }) => {
		await userEvent.tab()
		await expect(canvas.getByRole('checkbox', { name: 'Select wx-q31' })).toHaveFocus()
		await userEvent.keyboard(' ')
		await expect(args.onSelectedChange).toHaveBeenCalledWith(true)
		await userEvent.tab()
		await expect(canvas.getByRole('link', { name: nightlyImport.title })).toHaveFocus()
		await userEvent.tab()
		await expect(canvas.getByRole('link', { name: 'shipper, Autopilot, Claude Code: open the session in the Agent Registry' })).toHaveFocus()
		await userEvent.tab()
		await expect(canvas.getByRole('button', { name: 'Copy wx-q31' })).toHaveFocus()
	},
}

// The link covers the row, except where something else can be pressed.
export const WhatAPressReaches: Story = {
	play: async ({ canvas, canvasElement }) => {
		const reached = (element: Element) => {
			const box = element.getBoundingClientRect()
			return document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)
		}
		const title = canvas.getByRole('link', { name: nightlyImport.title })
		await expect(reached(canvas.getByText('Dec 14'))).toBe(title)
		await expect(reached(canvas.getByText(/Suggested/))).toBe(title)
		await expect(reached(canvas.getByText(/weather-app/))).toBe(title)
		const controls = within(canvasElement)
		for (const control of [controls.getByRole('checkbox'), controls.getByRole('button'), controls.getByRole('link', { name: /Registry/ })]) {
			const hit = reached(control)
			await expect(control === hit || control.contains(hit)).toBe(true)
		}
	},
}

// The row fits the list's own width, not the screen's: each list here is as wide as one phone.
export const PhoneWidths: Story = {
	render: () => (
		<>
			{[320, 360, 375, 390, 440].map((width) => (
				<li key={width} style={{ width, maxWidth: '100%', listStyle: 'none' }}>
					<ul style={{ padding: 0 }}>
						<FeedRow {...nightlyImport} id="wx-q1031" when="Dec 30" onSelectedChange={fn()} />
					</ul>
				</li>
			))}
		</>
	),
	play: async ({ canvas }) => {
		const whole = (words: HTMLElement) => expect(words.scrollWidth).toBeLessThanOrEqual(words.clientWidth)
		for (const project of canvas.getAllByTitle(/^weather-app/)) await whole(project)
		for (const agent of canvas.getAllByText('shipper')) await whole(agent)
		// The id starts where the project does, and is on the last line with the date.
		const starts = (element: Element) => element.getBoundingClientRect().left
		await expect(Math.abs(starts(canvas.getAllByText('wx-q1031')[0]) - starts(canvas.getAllByTitle(/^weather-app/)[0]))).toBeLessThan(1)
		const lines = canvas.getAllByRole('button', { name: 'Copy wx-q1031' }).map((id, index) => id.getBoundingClientRect().bottom - canvas.getAllByText('Dec 30')[index].getBoundingClientRect().bottom)
		for (const apart of lines) await expect(Math.abs(apart)).toBeLessThan(2)
	},
}

// Rows whose titles take the same lines are as tall as each other, whatever the second line carries.
export const SameHeight: Story = {
	render: () => (
		<List
			rows={[
				nightlyImport,
				{ ...outOfPrint, urgent: true },
				{ ...followUps, trouble: { is: 'held', until: '14:30' } },
				{ ...outOfPrint, id: 'bk-q21', suggested: undefined, answer: 'Show them, marked', trouble: { is: 'not-delivered' } },
			]}
		/>
	),
	play: async ({ canvas }) => {
		const heights = canvas.getAllByRole('listitem').map((row) => row.getBoundingClientRect().height)
		await expect(new Set(heights).size, `heights: ${heights.join(', ')}`).toBe(1)
	},
}

// One answer goes to all of them, so they share a row, and each is a click away.
export const SeveralOnOneBlocker: Story = {
	args: {
		together: [
			{ id: 'wx-q31', task: '0140', title: nightlyImport.title, href: '#wx-q31' },
			{ id: 'wx-q33', task: '0143', title: 'Load the three missing nights now?', href: '#wx-q33' },
			{ id: 'wx-q36', task: '0151', title: 'Send the monthly report with a hole in it?', href: '#wx-q36' },
		],
	},
	play: async ({ canvas }) => {
		await expect(canvas.getByText('3 questions')).toBeVisible()
		await expect(canvas.getByRole('link', { name: '0143' })).toHaveAttribute('title', 'Load the three missing nights now?')
	},
}
