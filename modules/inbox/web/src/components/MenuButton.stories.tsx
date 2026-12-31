import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent } from 'storybook/test'
import { MoreIcon } from '../icons'
import { MenuButton } from './MenuButton'
import pill from './pill.module.css'

const dismiss = fn()

const meta = {
	component: MenuButton,
	args: {
		label: 'More actions',
		face: <MoreIcon />,
		className: pill.pill,
		items: [
			{ label: 'Dismiss', onSelect: dismiss, shortcut: 'E' },
			{ label: 'Leave feedback', onSelect: fn() },
		],
	},
	decorators: [
		(Story) => (
			<div style={{ display: 'flex', justifyContent: 'flex-end', minHeight: 160 }}>
				<div>
					<Story />
				</div>
			</div>
		),
	],
} satisfies Meta<typeof MenuButton>

export default meta
type Story = StoryObj<typeof meta>

export const Closed: Story = {}

export const Open: Story = { play: async ({ canvas }) => userEvent.click(canvas.getByRole('button', { name: 'More actions' })) }

export const OneDisabled: Story = {
	args: { items: [{ label: 'Improve with feedback…', onSelect: fn(), disabled: true }, { label: 'Leave feedback', onSelect: fn() }] },
	play: Open.play,
}

export const Picked: Story = {
	play: async ({ canvas }) => {
		dismiss.mockClear()
		await userEvent.click(canvas.getByRole('button', { name: 'More actions' }))
		await userEvent.click(canvas.getByRole('button', { name: 'Dismiss' }))
		await expect(dismiss).toHaveBeenCalledOnce()
		await expect(canvas.queryByRole('button', { name: 'Dismiss' })).toBeNull()
		await expect(canvas.getByRole('button', { name: 'More actions' })).toHaveFocus()
	},
}
