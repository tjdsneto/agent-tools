import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, userEvent } from 'storybook/test'
import { digest, messages } from '../stories/madeUpEntry'
import { Button } from './Button'
import { Thread } from './Thread'

const meta = { component: Thread, args: { messages } } satisfies Meta<typeof Thread>

export default meta
type Story = StoryObj<typeof meta>

export const Conversation: Story = {}

export const NewPage: Story = {
	args: { messages: [...messages, { id: 4, from: 'agent', html: '<p>It is on the picture now, in grey.</p>', newPage: true, when: '08:19', at: '2026-12-30T08:19:00-03:00' }] },
}

export const LongReply: Story = {
	args: { messages: [messages[0], { id: 2, from: 'agent', html: digest, when: 'Dec 14', at: '2026-12-14T10:05:00-03:00' }, { ...messages[2], from: 'me', text: 'https://weather.example/a/very/long/address/'.repeat(5) + '\n\nSee it there.', delivered: true }] },
}

// The last of his messages is on its way until the button is pressed.
function Live() {
	const [delivered, setDelivered] = useState(false)
	return (
		<>
			<Button onClick={() => setDelivered(true)}>The session reads it</Button>
			<Thread messages={messages.map((message) => (message.from === 'me' && message.id === 3 ? { ...message, delivered } : message))} />
		</>
	)
}

export const Lands: Story = {
	render: () => <Live />,
	play: async ({ canvas }) => {
		const mine = canvas.getAllByRole('listitem').at(-1)!
		await expect(mine).toHaveTextContent(', sent')
		await userEvent.click(canvas.getByRole('button'))
		await expect(mine).toHaveTextContent(', delivered')
	},
}
