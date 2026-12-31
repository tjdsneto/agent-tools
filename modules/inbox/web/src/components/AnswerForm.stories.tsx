import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fn, userEvent } from 'storybook/test'
import { choice, nightlyImport, stationsToMove } from '../stories/madeUp'
import { AnswerForm, type AnswerFormProps } from './AnswerForm'

// The page keeps the draft; here the story does.
function WithDraft(props: AnswerFormProps) {
	const [draft, setDraft] = useState(props.draft)
	return <AnswerForm {...props} draft={draft} onDraftChange={setDraft} />
}

const meta = {
	component: AnswerForm,
	args: {
		question: nightlyImport.title,
		control: choice,
		draft: { picks: [], words: '' },
		onDraftChange: fn(),
		onAnswer: fn(),
	},
	render: (args) => <WithDraft {...args} />,
} satisfies Meta<typeof AnswerForm>

export default meta
type Story = StoryObj<typeof meta>

export const Open: Story = {}

export const Picked: Story = { args: { draft: { picks: ['skip'], words: '' } } }

export const Other: Story = { args: { draft: { picks: ['other'], words: '' } } }

export const OwnOther: Story = {
	args: {
		control: {
			type: 'choice',
			options: [
				{ id: 'skip', label: 'Skip the rows it already has', recommended: true },
				{ id: 'drop', label: 'Drop the old rows' },
				{ id: 'other', label: 'Hold and ask the station first', description: 'Write who to ask below.' },
			],
		},
	},
	play: async ({ canvas, args }) => {
		await expect(canvas.getAllByRole('radio')).toHaveLength(3)
		await expect(canvas.queryByRole('radio', { name: /^Other/ })).toBeNull()
		await userEvent.click(canvas.getByRole('radio', { name: 'Hold and ask the station first' }))
		await userEvent.type(canvas.getByRole('textbox', { name: 'In your own words' }), 'Ask the harbour station.')
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		await expect(args.onAnswer).toHaveBeenCalledWith({ value: 'other', comment: 'Ask the harbour station.' })
	},
}

export const PickedWithAComment: Story = {
	args: { draft: { picks: ['skip'], words: 'Log how many it skipped.\nIf it is more than a hundred in one night, ask me again.' } },
}

export const Sending: Story = {
	args: {
		sending: { value: 'skip', comment: 'Log how many it skipped.' },
		draft: { picks: ['skip'], words: 'Log how many it skipped.' },
	},
	play: async ({ canvas, args }) => {
		await expect(canvas.getByRole('status')).toHaveTextContent('Sending your answer…')
		await userEvent.click(canvas.getByRole('radio', { name: 'Drop the old rows' }))
		await expect(canvas.getByRole('radio', { name: 'Skip the rows it already has Recommended' })).toBeChecked()
		await userEvent.click(canvas.getByRole('button', { name: 'Sending…' }))
		await expect(args.onAnswer).not.toHaveBeenCalled()
	},
}

export const NotSent: Story = {
	args: {
		draft: { picks: ['skip'], words: 'Log how many it skipped.' },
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
	args: { draft: { picks: ['other'], words: '' } },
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
		control: {
			type: 'choice',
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
	},
}

const nothingYet = { picks: [], words: '' }

export const Several: Story = {
	args: { question: 'Which stations move to the new network first?', control: stationsToMove, draft: { picks: ['north'], words: '' } },
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('checkbox', { name: 'Old railway bridge' }))
		await userEvent.click(canvas.getByRole('checkbox', { name: 'Windmill hill' }))
		await userEvent.click(canvas.getByRole('checkbox', { name: 'North harbour Recommended' }))
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		// In the order they were asked, not the one they were pressed in.
		await expect(args.onAnswer).toHaveBeenCalledWith({ value: ['hill', 'old'], comment: null })
	},
}

export const SeveralNothingPicked: Story = {
	args: { ...Several.args, draft: { picks: [], words: 'The ones by the sea.' } },
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		await expect(args.onAnswer).not.toHaveBeenCalled()
		await expect(canvas.getByText('Pick at least one, then send it.')).toBeVisible()
		await expect(canvas.getByRole('checkbox', { name: 'North harbour Recommended' })).toHaveFocus()
	},
}

export const ShortText: Story = {
	args: { question: 'What should the new station be called?', control: { type: 'text' }, draft: nothingYet },
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByText('Your answer'))
		await userEvent.keyboard('Lighthouse{Enter}')
		await expect(args.onAnswer).toHaveBeenCalledWith({ value: 'Lighthouse', comment: null })
	},
}

export const LongText: Story = {
	args: { question: 'What should the message to the stations say?', control: { type: 'text', long: true }, draft: nothingYet },
}

export const TextEmpty: Story = {
	args: { ...LongText.args },
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Send answer' }))
		await expect(args.onAnswer).not.toHaveBeenCalled()
		const field = canvas.getByRole('textbox', { name: /^Your answer.*What should the message to the stations say/ })
		await expect(field).toHaveFocus()
		await expect(field).toHaveAccessibleDescription('Write your answer, then send it.')
	},
}

export const Approve: Story = {
	args: { question: 'Turn on the new import tonight?', control: { type: 'approve' }, draft: nothingYet },
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Approve' }))
		await expect(args.onAnswer).toHaveBeenCalledWith({ value: 'approve', comment: null })
	},
}

export const Revising: Story = {
	args: { ...Approve.args, draft: { picks: [], words: 'Start it after midnight.' }, sending: { value: 'revise', comment: 'Start it after midnight.' } },
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Approve' }))
		await userEvent.click(canvas.getByRole('button', { name: 'Sending…' }))
		await expect(args.onAnswer).not.toHaveBeenCalled()
	},
}

export const HeldApprove: Story = { args: { ...Approve.args, locked: 'This session is out of tokens. You can answer at 14:30.' }, play: undefined }

// A change is asked for with a reason. The error says so, and the same button sends it.
export const ReviseWithoutWords: Story = {
	args: { ...Approve.args, control: { type: 'approve', revise: 'Request changes' } },
	play: async ({ canvas, args }) => {
		await userEvent.tab()
		await expect(canvas.getByRole('textbox', { name: 'Comment' })).toHaveFocus()
		await userEvent.tab()
		await userEvent.tab()
		await expect(canvas.getByRole('button', { name: 'Request changes' })).toHaveFocus()
		await userEvent.keyboard('{Enter}')
		await expect(args.onAnswer).not.toHaveBeenCalled()
		const comment = canvas.getByRole('textbox', { name: 'Comment' })
		await expect(comment).toHaveFocus()
		await expect(comment).toHaveAccessibleDescription('Say what to change here, then press Request changes.')
		await userEvent.keyboard('Start it after midnight.')
		await userEvent.click(canvas.getByRole('button', { name: 'Request changes' }))
		await expect(args.onAnswer).toHaveBeenCalledWith({ value: 'revise', comment: 'Start it after midnight.' })
	},
}

const lineComments = [
	{ id: '1', place: 'src/import.py:12–14', text: 'Count these before they are skipped.', href: '#c-1' },
	{ id: '2', place: 'src/import.py:41', text: 'This name says “duplicate”; the log says “repeated”.', href: '#c-2' },
]

// What to change is already said on the lines, so no words are asked for.
export const ChangesAskedForOnLines: Story = {
	args: { ...ReviseWithoutWords.args, lineComments },
	play: async ({ canvas, args }) => {
		await expect(canvas.getByRole('textbox', { name: 'Comment' })).toHaveAccessibleDescription('Optional')
		await userEvent.click(canvas.getByRole('button', { name: 'Request changes' }))
		await expect(args.onAnswer).toHaveBeenCalledWith({ value: 'revise', comment: null })
	},
}
