import type { Meta, StoryObj } from '@storybook/react-vite'
import { LineComments } from './LineComments'

const comments = [
	{ id: '1', place: 'src/import.py:12–14', text: 'Count these before they are skipped.', href: '#c-1' },
	{ id: '2', place: 'src/import.py:41', text: 'This name says “duplicate”; the log says “repeated”.\nPick one.', href: '#c-2' },
]

const meta = { component: LineComments, args: { comments } } satisfies Meta<typeof LineComments>

export default meta
type Story = StoryObj<typeof meta>

export const Two: Story = {}

export const One: Story = { args: { comments: comments.slice(0, 1) } }

export const Sent: Story = { args: { comments: comments.map(({ id, place, text }) => ({ id, place, text })) } }

export const LongPath: Story = {
	args: { comments: [{ id: '3', place: 'src/stations/firmware/readings/import_readings_from_every_station_that_reported_twice_during_the_night.py:1204–1391', text: 'Split this one.' }] },
}
