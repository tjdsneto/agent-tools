import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent } from 'storybook/test'
import { digest, longSummary } from '../stories/madeUpEntry'
import { Markdown } from './Markdown'

const meta = {
	component: Markdown,
	args: { html: digest, onImage: fn(), onText: fn() },
} satisfies Meta<typeof Markdown>

export default meta
type Story = StoryObj<typeof meta>

export const Everything: Story = {
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('link', { name: /^Readings stored/ }))
		await expect(args.onImage).toHaveBeenCalledWith({ name: 'readings.png', url: expect.stringMatching(/^data:/), size: 48213 })
		await userEvent.click(canvas.getByRole('link', { name: /import\.log/ }))
		await expect(args.onText).toHaveBeenCalledWith({ name: 'import.log', url: '#log', size: 20480 })
	},
}

export const OnAPanel: Story = {
	args: { html: longSummary + digest, onPanel: true },
	decorators: [
		(Story) => (
			<div style={{ padding: 16, borderRadius: 12, background: 'var(--surf)' }}>
				<Story />
			</div>
		),
	],
}

// The Inbox turns what the agent wrote as HTML into text before it gets here.
export const HtmlTheAgentWrote: Story = { args: { html: '<p>&lt;b&gt;Bold&lt;/b&gt; is written as it came, and so is &lt;script&gt;.</p>' } }

export const LongWords: Story = {
	args: {
		html: `<p>${'import_readings_from_every_station_'.repeat(8)}</p><pre><code>${'a-very-long-command --with-many-flags '.repeat(8)}</code></pre><table><thead><tr>${'<th>A column</th>'.repeat(14)}</tr></thead><tbody><tr>${'<td>value</td>'.repeat(14)}</tr></tbody></table>`,
	},
}
