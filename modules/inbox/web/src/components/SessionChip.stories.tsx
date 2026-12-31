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

export const Autopilot: Story = {
	args: { name: 'shipper', mode: 'autopilot', harness: 'agy' },
	play: async ({ canvas }) => {
		await expect(canvas.getByText('shipper')).toBeVisible()
		await expect(canvas.getByRole('link', { name: 'shipper, Autopilot, Antigravity: open the session in the Agent Registry' })).toBeVisible()
	},
}

// Nobody was in the chat, and it was not the autopilot.
export const Unattended: Story = {
	args: { mode: 'unattended' },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('link', { name: 'Unattended, Claude Code: open the session in the Agent Registry' })).toBeVisible()
	},
}

// A harness with no logo has the drawing for any AI, and is named in the tooltip. Every harness is in Icons.
export const AnotherHarness: Story = {
	args: { name: 'worker', mode: 'autopilot', harness: 'another' },
	play: async ({ canvas, canvasElement }) => {
		await expect(canvas.getByRole('link', { name: 'worker, Autopilot, another: open the session in the Agent Registry' })).toBeVisible()
		await expect(canvasElement.querySelector('[data-generic]')).toBeVisible()
	},
}

// How it was running is not known, so nothing is drawn for it.
export const ModeNotKnown: Story = { args: { mode: undefined } }

// The rest about the session is in the tooltip, and read after the name.
export const WithDetails: Story = {
	args: { name: 'shipper', mode: 'autopilot', details: ['Item 0140', 'Nightly import fixes', 'Working on: Make the nightly import finish', 'Last seen 20 min ago'] },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('link')).toHaveAccessibleDescription('Item 0140. Nightly import fixes. Working on: Make the nightly import finish. Last seen 20 min ago')
	},
}

// A script has no session to open, so this is not a link.
export const Script: Story = {
	args: { name: 'nightly-import', mode: 'unattended', harness: undefined, href: undefined },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('img', { name: 'nightly-import, Unattended' })).toBeVisible()
		await expect(canvas.queryByRole('link')).toBeNull()
	},
}

// The autopilot asked for itself and not for one of its agents. It is named once.
export const TheAutopilotItself: Story = {
	args: { name: 'autopilot', mode: 'autopilot', harness: undefined, href: undefined },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('img', { name: 'autopilot' })).toBeVisible()
	},
}

// The name gives way to the room there is. Both icons stay.
export const LongName: Story = {
	args: { name: 'catalogue-and-translations-mismatch-finder', mode: 'autopilot', harness: 'codex' },
	decorators: [
		(Story) => (
			<div style={{ display: 'flex', width: 180 }}>
				<Story />
			</div>
		),
	],
	play: async ({ canvas }) => {
		const chip = canvas.getByRole('link').getBoundingClientRect()
		await expect(chip.width).toBeLessThanOrEqual(180)
		for (const icon of canvas.getByRole('link').querySelectorAll('svg')) {
			await expect(icon.getBoundingClientRect().width).toBeGreaterThanOrEqual(14)
			await expect(icon.getBoundingClientRect().right).toBeLessThan(chip.right)
		}
	},
}

export const NothingKnown: Story = {
	args: { mode: undefined, harness: undefined },
	play: async ({ canvas }) => {
		await expect(canvas.queryByRole('link')).toBeNull()
	},
}
