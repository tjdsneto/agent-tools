import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent } from 'storybook/test'
import { StaleToast } from './StaleToast'

const meta = { component: StaleToast, args: { onReload: fn() } } satisfies Meta<typeof StaleToast>

export default meta
type Story = StoryObj<typeof meta>

export const Shown: Story = {
	play: async ({ canvas, args }) => {
		await expect(canvas.getByRole('status')).toHaveTextContent('This page changed.')
		await userEvent.click(canvas.getByRole('button', { name: 'Reload' }))
		await expect(args.onReload).toHaveBeenCalledOnce()
	},
}

export const OverTheAnswerButtons: Story = { args: { raised: true } }
