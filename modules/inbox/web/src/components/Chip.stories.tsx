import type { Meta, StoryObj } from '@storybook/react-vite'
import { BlockedIcon } from '../icons'
import { Chip } from './Chip'

const meta = {
	component: Chip,
	args: { tone: 'red', dot: true, children: 'Not delivered' },
} satisfies Meta<typeof Chip>

export default meta
type Story = StoryObj<typeof meta>

export const WithDot: Story = {}

export const EveryTone: Story = {
	render: () => (
		<div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
			<Chip tone="red">Urgent</Chip>
			<Chip tone="red" dot>
				Not delivered
			</Chip>
			<Chip tone="amber" dot>
				Held until ~14:30
			</Chip>
			<Chip tone="green" dot>
				Delivered
			</Chip>
			<Chip tone="blue">Unread</Chip>
			<Chip tone="grey" icon={<BlockedIcon />}>
				Can’t be answered
			</Chip>
		</div>
	),
}
