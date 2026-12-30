import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent } from 'storybook/test'
import { Button } from './Button'

const meta = { component: Button, args: { children: 'Send again', onClick: fn() } } satisfies Meta<typeof Button>

export default meta
type Story = StoryObj<typeof meta>

export const Primary: Story = { args: { primary: true } }

export const Secondary: Story = { args: { children: 'Dismiss' } }

export const EveryState: Story = {
	render: () => (
		<div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, max-content)', gap: 12 }}>
			<Button primary>Send again</Button>
			<Button>Dismiss</Button>
			<Button primary busy>
				Sending…
			</Button>
			<Button busy>Dismissing…</Button>
			<Button primary disabled>
				Send again
			</Button>
			<Button disabled>Dismiss</Button>
		</div>
	),
}

// It keeps the focus while it works, and a second press does nothing.
export const Busy: Story = {
	args: { primary: true, busy: true, children: 'Sending…' },
	play: async ({ canvas, args }) => {
		await userEvent.tab()
		await expect(canvas.getByRole('button', { name: 'Sending…' })).toHaveFocus()
		await userEvent.keyboard('{Enter}')
		await expect(args.onClick).not.toHaveBeenCalled()
	},
}

export const Keyboard: Story = {
	args: { primary: true },
	play: async ({ args }) => {
		await userEvent.tab()
		await userEvent.keyboard(' ')
		await expect(args.onClick).toHaveBeenCalledOnce()
	},
}
