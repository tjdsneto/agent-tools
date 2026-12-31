import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn } from 'storybook/test'
import { header } from '../stories/madeUpEntry'
import { EntryHeader } from './EntryHeader'
import { ImproveButton } from './ImproveButton'

const improve = <ImproveButton onImprove={fn()} onImproveWith={fn()} onReview={fn()} />

const meta = { component: EntryHeader, args: { ...header, action: improve } } satisfies Meta<typeof EntryHeader>

export default meta
type Story = StoryObj<typeof meta>

export const Question: Story = {
	play: async ({ canvas }) => {
		// The heading is what it asks. The id beside it is a button of its own.
		await expect(canvas.getByRole('heading', { level: 1 })).toHaveAccessibleName(header.title)
		await expect(canvas.getByRole('button', { name: 'Copy wx-q31' })).toBeVisible()
	},
}

export const Urgent: Story = { args: { priority: 'urgent' } }

export const LowPriority: Story = { args: { priority: 'low' } }

export const Today: Story = { args: { when: '09:38', ago: '2 h ago' } }

export const CannotBeAnswered: Story = { args: { action: undefined } }

export const Withdrawn: Story = { args: { ended: 'Withdrawn', action: undefined } }

export const FromAScript: Story = {
	args: { id: 'wx-r52', title: 'The nightly import ran: 1,204 new readings, none skipped', asker: 'nightly-import', session: { mode: 'unattended' }, when: '06:02', ago: '3 h ago' },
}

// All that is known of who asked is that someone was in the chat.
export const FromAChat: Story = {
	args: { asker: undefined, session: { mode: 'attended' } },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('img', { name: 'Attended' })).toBeVisible()
		await expect(canvas.queryByText(/autopilot/i)).toBeNull()
	},
}

export const NobodyKnown: Story = { args: { asker: undefined, session: undefined } }

export const LongWords: Story = {
	args: {
		id: 'weather-readings-q1031',
		title: 'Should `import_readings_from_every_station_that_reported_twice()` keep the first copy of a reading, the second one, or whichever of the two arrived closer to the hour it was measured at?',
		project: { name: 'weather-app-station-firmware-and-bench-tools', initials: 'WS' },
		asker: 'Look into why the nightly import stops, then fix it and load the three missing nights',
		priority: 'urgent',
	},
}
