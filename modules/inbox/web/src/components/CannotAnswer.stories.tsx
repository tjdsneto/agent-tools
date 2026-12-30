import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent } from 'storybook/test'
import { CannotAnswer } from './CannotAnswer'

const meta = { component: CannotAnswer, args: { onDismiss: fn() } } satisfies Meta<typeof CannotAnswer>

export default meta
type Story = StoryObj<typeof meta>

export const Open: Story = {}

export const Dismissing: Story = { args: { dismissing: true } }

export const NotDismissed: Story = { args: { failure: 'It was not dismissed: the Inbox did not reply. Try again.' } }

export const Keyboard: Story = {
	play: async ({ canvas, args }) => {
		await userEvent.tab()
		await expect(canvas.getByRole('button', { name: 'Dismiss' })).toHaveFocus()
		await userEvent.keyboard('{Enter}')
		await expect(args.onDismiss).toHaveBeenCalledOnce()
	},
}
