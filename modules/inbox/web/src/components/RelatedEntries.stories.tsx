import type { Meta, StoryObj } from '@storybook/react-vite'
import { RelatedEntries } from './RelatedEntries'

const meta = {
	component: RelatedEntries,
	args: {
		label: 'On this topic',
		entries: [
			{ id: 'wx-q33', title: 'Load the three missing nights now?', href: '#wx-q33', ago: '15 d ago', at: '2026-12-15T09:00:00-03:00' },
			{ id: 'wx-q22', title: 'Which hour should the nightly import start at?', href: '#wx-q22', ago: '29 d ago', at: '2026-12-01T09:00:00-03:00', state: { text: 'Answered', tone: 'green', ticks: 'two' } },
			{ id: 'wx-q25', title: 'Which readings go first when the queue is full?', href: '#wx-q25', ago: '29 d ago', at: '2026-12-01T16:20:00-03:00', state: { text: 'Answered, not delivered', tone: 'red', ticks: 'one' } },
			{ id: 'wx-q12', title: 'Keep the readings of a station after it is taken down, or move them to the archive with the station itself?', href: '#wx-q12', ago: '41 d ago', at: '2026-11-19T10:00:00-03:00', state: { text: 'Withdrawn', tone: 'grey' } },
			{ id: 'wx-r52', title: 'The nightly import ran: 1,204 new readings, none skipped', href: '#wx-r52', ago: '3 h ago', at: '2026-12-30T06:02:00-03:00', state: { text: 'Unread', tone: 'blue' } },
			{ id: 'wx-q41', title: 'Move the lake station to the north shore?', href: '#wx-q41', ago: '1 h ago', at: '2026-12-30T08:40:00-03:00', state: { text: 'Held', tone: 'amber' } },
		],
	},
} satisfies Meta<typeof RelatedEntries>

export default meta
type Story = StoryObj<typeof meta>

export const EveryState: Story = {}

export const One: Story = { args: { label: 'On this issue', entries: meta.args.entries.slice(0, 1) } }
