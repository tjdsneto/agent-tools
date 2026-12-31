import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent } from 'storybook/test'
import { AskMore } from './AskMore'

const meta = { component: AskMore, args: { onMoreInfo: fn(), onSimplify: fn(), onFollowUp: fn() } } satisfies Meta<typeof AskMore>

export default meta
type Story = StoryObj<typeof meta>

export const BeforeAnAnswer: Story = {}

export const AfterAnAnswer: Story = { args: { onMoreInfo: undefined, onSimplify: undefined } }

export const Asking: Story = {
	args: { asking: 'more' },
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Asking…' }))
		await userEvent.click(canvas.getByRole('button', { name: 'Simplify' }))
		await expect(args.onMoreInfo).not.toHaveBeenCalled()
		await expect(args.onSimplify).not.toHaveBeenCalled()
	},
}

export const Failed: Story = { args: { failure: 'It was not sent: the Inbox did not reply. Try again.' } }
