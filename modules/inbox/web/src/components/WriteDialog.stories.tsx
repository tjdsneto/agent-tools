import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fn, userEvent } from 'storybook/test'
import { WriteDialog, type WriteDialogProps } from './WriteDialog'

function Kept(props: WriteDialogProps) {
	const [text, setText] = useState(props.text)
	return <WriteDialog {...props} text={text} onTextChange={setText} />
}

const meta = {
	component: WriteDialog,
	render: (args) => <Kept {...args} />,
	args: {
		title: 'Ask follow up',
		hint: 'The agent’s reply shows on this page. The question stays open.',
		label: 'Follow-up message',
		placeholder: 'Message the agent',
		submit: 'Send',
		missing: 'Write your message, then send it.',
		text: '',
		onTextChange: fn(),
		onSend: fn(),
		onClose: fn(),
	},
} satisfies Meta<typeof WriteDialog>

export default meta
type Story = StoryObj<typeof meta>

export const FollowUp: Story = {
	play: async ({ canvas, args }) => {
		// It opens ready to write in.
		await expect(canvas.getByRole('textbox', { name: 'Follow-up message' })).toHaveFocus()
		await userEvent.keyboard('  Do the stations send the same value twice?  ')
		await userEvent.click(canvas.getByRole('button', { name: 'Send' }))
		await expect(args.onSend).toHaveBeenCalledWith('Do the stations send the same value twice?')
	},
}

export const ImproveWithFeedback: Story = {
	args: {
		title: 'Improve with feedback',
		hint: 'Tell the crafter what is unclear, missing, or too wordy. It will rewrite this entry.',
		label: 'Improve feedback',
		placeholder: 'What is wrong or hard to follow?',
		submit: 'Improve',
		missing: 'Write what to improve, then send it.',
	},
}

export const SentEmpty: Story = {
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Send' }))
		await expect(args.onSend).not.toHaveBeenCalled()
		const field = canvas.getByRole('textbox')
		await expect(field).toHaveFocus()
		await expect(field).toHaveAccessibleDescription('Write your message, then send it.')
	},
}

export const Sending: Story = { args: { text: 'Do the stations send the same value twice?', sending: true } }

export const Failed: Story = { args: { text: 'Do the stations send the same value twice?', failure: 'It was not sent: the Inbox did not reply. Try again.' } }
