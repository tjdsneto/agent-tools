import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect } from 'storybook/test'
import { Notice } from './Notice'

const meta = { component: Notice, args: { tone: 'amber', children: 'This session is out of tokens. You can answer at 14:30.' } } satisfies Meta<typeof Notice>

export default meta
type Story = StoryObj<typeof meta>

export const NotNow: Story = {}

export const GoingOn: Story = { args: { tone: 'blue', busy: true, children: 'Improving… (round 2)' } }

export const Failed: Story = {
	args: { tone: 'red', children: 'The answer was not sent: the Inbox did not reply. What you wrote is still here. Send it again.' },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('alert')).toBeVisible()
	},
}

export const ToKnow: Story = {
	args: {
		tone: 'blue',
		children: (
			<>
				The blocker is <code>nightly-import-stops</code>.
			</>
		),
	},
}
