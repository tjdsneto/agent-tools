import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fn, userEvent } from 'storybook/test'
import { importOptions, nightlyImport } from '../stories/madeUp'
import { ChoiceAnswer, type ChoiceAnswerProps } from './ChoiceAnswer'

// The page keeps the draft; here the story does.
function WithDraft(props: ChoiceAnswerProps) {
	const [draft, setDraft] = useState(props.draft)
	return <ChoiceAnswer {...props} draft={draft} onDraftChange={setDraft} />
}

const meta = {
	component: ChoiceAnswer,
	args: {
		question: nightlyImport.title,
		options: importOptions,
		draft: { pick: null, comment: '' },
		onDraftChange: fn(),
		onAnswer: fn(),
	},
	render: (args) => <WithDraft {...args} />,
} satisfies Meta<typeof ChoiceAnswer>

export default meta
type Story = StoryObj<typeof meta>

export const Open: Story = {}

export const Picked: Story = { args: { draft: { pick: 'skip', comment: '' } } }

export const Other: Story = { args: { draft: { pick: 'other', comment: '' } } }

export const PickedWithAComment: Story = {
	args: { draft: { pick: 'skip', comment: 'Log how many it skipped.\nIf it is more than a hundred in one night, ask me again.' } },
}

export const Sending: Story = {
	args: { sending: true, draft: { pick: 'skip', comment: 'Log how many it skipped.' } },
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('radio', { name: 'Drop the old rows' }))
		await expect(canvas.getByRole('radio', { name: 'Skip the rows it already has Recommended' })).toBeChecked()
		await userEvent.click(canvas.getByRole('button', { name: 'Sending…' }))
		await expect(args.onAnswer).not.toHaveBeenCalled()
	},
}

export const NotSent: Story = {
	args: {
		draft: { pick: 'skip', comment: 'Log how many it skipped.' },
		failure: 'The answer was not sent: the Inbox did not reply. What you wrote is still here. Send it again.',
	},
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		await expect(args.onAnswer).toHaveBeenCalledWith({ value: 'skip', comment: 'Log how many it skipped.' })
	},
}

export const Held: Story = {
	args: { locked: 'This session is out of tokens. You can answer at 14:30.' },
	play: async ({ canvas }) => {
		for (const radio of canvas.getAllByRole('radio')) await expect(radio).toBeDisabled()
		await expect(canvas.getByRole('button', { name: 'Send answer' })).toBeDisabled()
	},
}

export const NothingPicked: Story = {
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		await expect(args.onAnswer).not.toHaveBeenCalled()
		await expect(canvas.getByText('Pick an answer or write one, then send it.')).toBeVisible()
		await expect(canvas.getByRole('radio', { name: 'Skip the rows it already has Recommended' })).toHaveFocus()
	},
}

export const OtherWithoutWords: Story = {
	args: { draft: { pick: 'other', comment: '' } },
	play: async ({ canvas, args }) => {
		const words = canvas.getByRole('textbox', { name: 'In your own words' })
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		await expect(args.onAnswer).not.toHaveBeenCalled()
		await expect(words).toHaveFocus()
		await expect(words).toBeInvalid()
		await expect(words).toHaveAccessibleDescription('Write your answer, or pick one of the options.')
	},
}

// Typing clears the error, and the words alone are the answer.
export const CommentAlone: Story = {
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		await userEvent.type(canvas.getByRole('textbox', { name: 'Comment' }), 'Ask the station first.')
		await expect(canvas.queryByText('Pick an answer or write one, then send it.')).toBeNull()
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		await expect(args.onAnswer).toHaveBeenCalledWith({ value: 'other', comment: 'Ask the station first.' })
	},
}

// Answering without the mouse: the recommended option comes first, the arrows move, Enter sends.
export const KeyboardOnly: Story = {
	play: async ({ canvas, args }) => {
		await userEvent.tab()
		await expect(canvas.getByRole('radio', { name: 'Skip the rows it already has Recommended' })).toHaveFocus()
		await userEvent.keyboard(' ')
		await userEvent.keyboard('{ArrowDown}')
		await expect(canvas.getByRole('radio', { name: 'Wait until the old import has finished' })).toBeChecked()
		await userEvent.tab()
		await userEvent.keyboard('Only this week.')
		await userEvent.tab()
		await expect(canvas.getByRole('button', { name: 'Send answer' })).toHaveFocus()
		await userEvent.keyboard('{Enter}')
		await expect(args.onAnswer).toHaveBeenCalledWith({ value: 'wait', comment: 'Only this week.' })
	},
}

// On a phone the send bar floats over the options. It must not cover the one the keyboard is on.
export const LongOptions: Story = {
	play: async ({ canvas }) => {
		const bar = canvas.getByRole('button', { name: 'Send answer' }).parentElement!
		await userEvent.tab()
		for (let presses = 0; presses < 6; presses++) {
			await userEvent.keyboard('{ArrowDown}')
			const focused = document.activeElement!.getBoundingClientRect()
			await expect(focused.top).toBeGreaterThanOrEqual(0)
			await expect(focused.bottom).toBeLessThanOrEqual(bar.getBoundingClientRect().top)
		}
		await expect(canvas.getByRole('radio', { name: 'Other' })).toBeChecked()
		// The list has to be longer than the screen for this to say anything.
		if (matchMedia('(max-width: 759px)').matches) await expect(window.scrollY).toBeGreaterThan(0)
	},
	args: {
		options: [
			{
				id: 'one',
				label: 'Import everything again from the first day, in a second table, and swap the two tables when the count of readings is the same in both',
				description: 'Takes the whole night. The charts keep showing the old numbers until the swap, and nothing is lost if it stops halfway.',
				recommended: true,
			},
			{ id: 'two', label: 'cooperative-weather-station-network/imports/2026-12-14T03:00:00-nightly-readings.partial.json', description: 'Use this file as it is.' },
			{ id: 'three', label: 'Stop' },
			{ id: 'four', label: 'Ask each station', description: 'Sends the station the two rows side by side, and waits up to three days for it to say which one is right.' },
			{ id: 'five', label: 'Keep both rows and mark the older one', description: 'The charts count both until somebody goes through the marked ones by hand.' },
			{ id: 'six', label: 'Leave it for January', description: 'The import stays off until then, so the charts end on Friday.' },
		],
	},
}
