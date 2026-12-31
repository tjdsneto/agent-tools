import type { Meta, StoryObj } from '@storybook/react-vite'
import { TopicPath } from './TopicPath'

const meta = { component: TopicPath, args: { topics: ['weather-app', 'Nightly import', 'Repeated readings'] } } satisfies Meta<typeof TopicPath>

export default meta
type Story = StoryObj<typeof meta>

export const Three: Story = {}

export const One: Story = { args: { topics: ['Nightly import'] } }

export const Long: Story = { args: { topics: ['weather-app', 'Look into why the nightly import stops at repeated readings, then fix it', 'Load the three missing nights by hand while the fix waits for its review'] } }
