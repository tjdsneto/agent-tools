import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect } from 'storybook/test'
import { SessionChip } from './SessionChip'

const href = 'http://127.0.0.1:8765/session/made-up-1'

const meta = {
	component: SessionChip,
	args: { mode: 'attended', harness: 'claude', href },
} satisfies Meta<typeof SessionChip>

export default meta
type Story = StoryObj<typeof meta>

export const Attended: Story = {}

export const Autopilot: Story = { args: { mode: 'autopilot' } }

// Nobody was in the chat, and it was not the autopilot: the same clock, another word.
export const Unattended: Story = {
	args: { mode: 'unattended' },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('link', { name: 'Unattended, Claude Code: open the session in the Agent Registry' })).toBeVisible()
	},
}

export const EveryKind: Story = {
	render: () => (
		<table style={{ borderSpacing: '8px 16px', margin: '0 -8px', textAlign: 'left' }}>
			<thead>
				<tr>
					<th scope="col">Harness</th>
					<th scope="col">Attended</th>
					<th scope="col">Autopilot</th>
					<th scope="col">Not known</th>
				</tr>
			</thead>
			<tbody>
				{['claude', 'codex', 'cursor', 'hermes'].map((harness) => (
					<tr key={harness}>
						<th scope="row" style={{ fontWeight: 400 }}>
							{harness}
						</th>
						<td>
							<SessionChip mode="attended" harness={harness} href={href} />
						</td>
						<td>
							<SessionChip mode="autopilot" harness={harness} href={href} />
						</td>
						<td>
							<SessionChip harness={harness} href={href} />
						</td>
					</tr>
				))}
			</tbody>
		</table>
	),
}

// The rest about the session is in the tooltip, and read after the name.
export const WithDetails: Story = {
	args: { mode: 'autopilot', details: ['Nightly import fixes', 'Working on: Make the nightly import finish', 'Last seen 20 min ago'] },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('link')).toHaveAccessibleDescription('Nightly import fixes. Working on: Make the nightly import finish. Last seen 20 min ago')
	},
}

// A script has no session to open, so this is not a link.
export const NoSession: Story = {
	args: { mode: 'unattended', harness: undefined, href: undefined },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('img', { name: 'Unattended' })).toBeVisible()
		await expect(canvas.queryByRole('link')).toBeNull()
	},
}

export const NothingKnown: Story = {
	args: { mode: undefined, harness: undefined },
	play: async ({ canvas }) => {
		await expect(canvas.queryByRole('link')).toBeNull()
	},
}
