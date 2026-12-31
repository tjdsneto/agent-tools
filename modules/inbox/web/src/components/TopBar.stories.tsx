import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn } from 'storybook/test'
import { filterFields, viewTabs } from '../stories/madeUpEntry'
import { TopBar } from './TopBar'

const meta = {
	component: TopBar,
	args: {
		back: '#list',
		picker: { projects: [{ key: 'weather', name: 'weather-app', registered: true }], value: null, onChange: fn() },
		tabs: viewTabs,
		filters: { fields: filterFields, on: 0, onChange: fn(), onClear: fn() },
		list: { open: true, onToggle: fn() },
		more: [{ label: 'Dismiss', onSelect: fn(), shortcut: 'E' }],
		next: { href: '#next' },
	},
	decorators: [
		(Story) => (
			<div style={{ margin: '-20px calc(50% - 50vw) 0' }}>
				<Story />
			</div>
		),
	],
} satisfies Meta<typeof TopBar>

export default meta
type Story = StoryObj<typeof meta>

export const Question: Story = {
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('link', { name: 'Next' })).toHaveAttribute('rel', 'next')
		await expect(canvas.getByRole('button', { name: 'List' })).toHaveAttribute('aria-expanded', 'true')
	},
}

export const Last: Story = {
	args: { next: { href: '#list', last: true }, list: { open: false, onToggle: fn() } },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('link', { name: 'Finish' })).toBeVisible()
	},
}

export const ListOnItsWay: Story = { args: { next: undefined, picker: undefined, tabs: viewTabs.map(({ label, href, current }) => ({ label, href, current })) } }

export const Narrowed: Story = {
	args: {
		filters: { fields: filterFields, on: 2, onChange: fn(), onClear: fn() },
		picker: { projects: [{ key: 'long', name: 'weather-app-station-firmware', registered: true }], value: 'long', onChange: fn() },
	},
}

// A run: nothing to list, to dismiss or to go on to.
export const ARun: Story = { args: { filters: undefined, list: undefined, more: [], next: { href: '#list', last: true } } }
