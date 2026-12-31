import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect } from 'storybook/test'
import { viewTabs } from '../stories/madeUpEntry'
import { ViewTabs } from './ViewTabs'

const meta = { component: ViewTabs, args: { tabs: viewTabs } } satisfies Meta<typeof ViewTabs>

export default meta
type Story = StoryObj<typeof meta>

export const WithCounts: Story = {
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('link', { current: 'page' })).toHaveAccessibleName('To answer 7 questions')
		await expect(canvas.getByRole('link', { name: 'Updates 12 unread' })).toBeVisible()
		await expect(canvas.getByRole('link', { name: 'Done' })).toBeVisible()
	},
}

export const NothingWaits: Story = { args: { tabs: viewTabs.map(({ label, href, current }) => ({ label, href, current })) } }
