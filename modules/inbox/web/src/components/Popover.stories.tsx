import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, userEvent } from 'storybook/test'
import { Popover } from './Popover'
import pill from './pill.module.css'

const meta = {
	component: Popover,
	args: {
		label: 'Station',
		face: 'Station',
		className: pill.pill,
		children: (close) => (
			<div style={{ display: 'grid', gap: 12, width: 240, padding: 16 }}>
				<label>
					Name <input type="text" defaultValue="North harbour" style={{ width: '100%', font: 'inherit' }} />
				</label>
				<button type="button" onClick={close}>
					Done
				</button>
			</div>
		),
	},
	decorators: [
		(Story) => (
			<div style={{ display: 'flex', justifyContent: 'flex-end', gap: 12, minHeight: 200 }}>
				<div>
					<button type="button">Before</button>
				</div>
				<div>
					<Story />
				</div>
				<div>
					<button type="button">After</button>
				</div>
			</div>
		),
	],
} satisfies Meta<typeof Popover>

export default meta
type Story = StoryObj<typeof meta>

export const Closed: Story = {}

export const Open: Story = { play: async ({ canvas }) => userEvent.click(canvas.getByRole('button', { name: 'Station' })) }

export const Disabled: Story = { args: { disabled: true } }

export const ByKeyboard: Story = {
	play: async ({ canvas }) => {
		const button = canvas.getByRole('button', { name: 'Station' })
		button.focus()
		await userEvent.keyboard('{Enter}{Tab}')
		await expect(canvas.getByRole('textbox', { name: 'Name' })).toHaveFocus()
		await userEvent.keyboard('{Escape}')
		await expect(canvas.queryByRole('textbox')).toBeNull()
		await expect(button).toHaveFocus()

		// Going past its end closes it too, and the focus stays where it went.
		await userEvent.keyboard('{Enter}{Tab}{Tab}{Tab}')
		await expect(canvas.queryByRole('textbox')).toBeNull()
		await expect(canvas.getByRole('button', { name: 'After' })).toHaveFocus()
	},
}

export const PressedOutside: Story = {
	play: async ({ canvas }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Station' }))
		await userEvent.click(canvas.getByRole('button', { name: 'Before' }))
		await expect(canvas.queryByRole('textbox')).toBeNull()
	},
}
