import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent } from 'storybook/test'
import { ImproveButton } from './ImproveButton'

const meta = {
	component: ImproveButton,
	args: { onImprove: fn(), onImproveWith: fn(), onReview: fn() },
	// It sits at the end of its line, and its menu opens towards the middle of the page.
	decorators: [
		(Story) => (
			<div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'flex-end', minHeight: 180 }}>
				<Story />
			</div>
		),
	],
} satisfies Meta<typeof ImproveButton>

export default meta
type Story = StoryObj<typeof meta>

export const Idle: Story = {
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Improve' }))
		await expect(args.onImprove).toHaveBeenCalledOnce()
	},
}

export const MenuOpen: Story = {
	play: async ({ canvas, args }) => {
		const more = canvas.getByRole('button', { name: 'More options' })
		await userEvent.click(more)
		await expect(more).toHaveAttribute('aria-expanded', 'true')
		await userEvent.click(canvas.getByRole('button', { name: 'Improve with feedback…' }))
		await expect(args.onImproveWith).toHaveBeenCalledOnce()
		await expect(more).toHaveFocus()
		await userEvent.keyboard('{Enter}')
	},
}

export const Running: Story = {
	args: { running: true },
	play: async ({ canvas, args }) => {
		await expect(canvas.getByRole('button', { name: 'Improve' })).toBeDisabled()
		await userEvent.click(canvas.getByRole('button', { name: 'More options' }))
		await expect(canvas.getByRole('button', { name: 'Improve with feedback…' })).toBeDisabled()
		await userEvent.click(canvas.getByRole('button', { name: 'Leave feedback' }))
		await expect(args.onReview).toHaveBeenCalledOnce()
	},
}
