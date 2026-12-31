import type { Meta, StoryObj } from '@storybook/react-vite'
import { ChangeHeader } from './ChangeHeader'

const meta = {
	component: ChangeHeader,
	args: {
		item: { id: '0140', title: 'The nightly import stops at repeated readings', url: '#0140', filed: '2026-12-11' },
		branch: 'fix/0140-repeated-readings',
		target: 'main',
		worktree: { path: '/home/me/weather-app-wt/0140-repeated-readings', openUrl: '#open', editor: 'Cursor' },
		size: { commits: 3, files: 5, added: 148, removed: 37 },
	},
} satisfies Meta<typeof ChangeHeader>

export default meta
type Story = StoryObj<typeof meta>

export const Everything: Story = {}

export const FolderRemoved: Story = { args: { worktree: { path: '/home/me/weather-app-wt/0140-repeated-readings', editor: 'Cursor' } } }

export const OneOfEach: Story = { args: { item: null, worktree: null, size: { commits: 1, files: 1, added: 2, removed: 0 } } }

export const NothingToCompare: Story = { args: { size: null, gone: { what: 'commit', name: 'a1b2c3d', repo: 'weather-app' } } }
