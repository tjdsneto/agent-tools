import type { Meta, StoryObj } from '@storybook/react-vite'
import { StateChip } from './StateChip'

const meta = { component: StateChip, args: { is: 'urgent' } } satisfies Meta<typeof StateChip>

export default meta
type Story = StoryObj<typeof meta>

export const Urgent: Story = {}

export const HeldUntil: Story = { args: { is: 'held', until: '14:30' } }

export const HeldWithNoTime: Story = { args: { is: 'held' } }

export const NotDelivered: Story = { args: { is: 'not-delivered' } }
