import type { Meta, StoryObj } from '@storybook/react-vite'
import { ChangeTabs } from './ChangeTabs'

const meta = {
	component: ChangeTabs,
	args: { current: 'entry', hrefs: { entry: '#entry', commits: '#commits', changes: '#changes' }, commits: 3, files: 5 },
} satisfies Meta<typeof ChangeTabs>

export default meta
type Story = StoryObj<typeof meta>

export const Entry: Story = {}

export const Changes: Story = { args: { current: 'changes' } }

export const NothingToCount: Story = { args: { commits: undefined, files: undefined } }
