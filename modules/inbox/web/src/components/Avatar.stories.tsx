import type { Meta, StoryObj } from '@storybook/react-vite'
import { Avatar } from './Avatar'

const picture =
	'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><rect width="40" height="40" fill="#0f766e"/><path d="M8 28 20 10l12 18Z" fill="#fde68a"/></svg>')

const meta = {
	component: Avatar,
	args: { project: { name: 'weather-app', initials: 'W' } },
} satisfies Meta<typeof Avatar>

export default meta
type Story = StoryObj<typeof meta>

export const Initials: Story = {}

export const Question: Story = { args: { kind: 'question' } }

export const Report: Story = { args: { kind: 'report' } }

export const Emoji: Story = { args: { project: { name: 'weather-app', initials: 'W', emoji: '⛅' } } }

export const Picture: Story = { args: { project: { name: 'weather-app', initials: 'W', picture } } }

export const Small: Story = { args: { small: true } }

export const SmallEmoji: Story = { args: { small: true, project: { name: 'weather-app', initials: 'W', emoji: '⛅' } } }

export const Faded: Story = { args: { faded: true } }

export const FadedPicture: Story = { args: { faded: true, project: { name: 'weather-app', initials: 'W', picture } } }

// A name's colour never changes. These seven take the seven there are.
export const EveryColour: Story = {
	render: () => (
		<div style={{ display: 'flex', flexWrap: 'wrap', gap: 12 }}>
			{['a', 'b', 'c', 'd', 'e', 'f', 'g'].map((name) => (
				<Avatar key={name} project={{ name, initials: name.toUpperCase() }} />
			))}
		</div>
	),
}
