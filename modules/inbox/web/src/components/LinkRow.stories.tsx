import type { Meta, StoryObj } from '@storybook/react-vite'
import { LinkRow } from './LinkRow'

const task = { label: 'weather-app 0140 · The nightly import stops at repeated readings', url: '#0140' }

const meta = { component: LinkRow, args: { links: [task] } } satisfies Meta<typeof LinkRow>

export default meta
type Story = StoryObj<typeof meta>

export const One: Story = {}

export const Several: Story = {
	args: {
		links: [
			task,
			{ label: 'See the three nights', url: '#nights', note: 'the charts as they are now, with the hole since Friday' },
			{ label: 'Read the import’s log', url: '#log', note: 'row 812 is where it stops' },
			{ label: 'Compare the two ways', url: '#compare' },
		],
	},
}

export const NoPageToOpen: Story = { args: { links: [], about: 'weather-app src/import.py' } }

export const Both: Story = { args: { about: 'weather-app src/import.py' } }

export const LongWords: Story = {
	args: { links: [{ label: 'import_readings_from_every_station_that_reported_twice_'.repeat(3), url: '#long', note: 'https://weather.example/a/very/long/address/'.repeat(4) }] },
}
