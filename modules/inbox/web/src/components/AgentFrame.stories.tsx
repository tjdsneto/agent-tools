import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, waitFor } from 'storybook/test'
import { agentPage, picture, silentPage } from '../stories/madeUpEntry'
import { AgentFrame } from './AgentFrame'

const readings = { url: picture(), size: 48213 }

const meta = {
	component: AgentFrame,
	args: {
		src: agentPage,
		sandbox: 'allow-scripts allow-popups',
		images: { 'readings.png': readings },
		files: [{ name: 'readings.png', url: picture() }],
		note: 'Answer below.',
		onChoice: fn(),
		onImage: fn(),
		onText: fn(),
		onUse: fn(),
	},
} satisfies Meta<typeof AgentFrame>

export default meta
type Story = StoryObj<typeof meta>

const frameOf = (canvasElement: HTMLElement) => canvasElement.querySelector('iframe')!

// What the page inside would send, from the page inside.
function says(frame: HTMLIFrameElement, inbox: string, value?: unknown) {
	window.dispatchEvent(new MessageEvent('message', { data: { inbox, value }, source: frame.contentWindow }))
}

export const Shown: Story = {
	play: async ({ canvasElement }) => {
		// It grows to what it holds, so the page scrolls and not the frame.
		await waitFor(() => expect(frameOf(canvasElement).clientHeight).toBeGreaterThan(80))
	},
}

export const WithChoicesInIt: Story = {
	args: { choices: ['skip', 'drop'], note: 'Click a choice in the picture to pick it below. Nothing is sent until you send the answer.' },
	play: async ({ canvasElement, args }) => {
		const frame = frameOf(canvasElement)
		says(frame, 'choice', 'skip')
		await expect(args.onChoice).toHaveBeenCalledExactlyOnceWith('skip')
		says(frame, 'image', 'readings.png')
		await expect(args.onImage).toHaveBeenCalledExactlyOnceWith({ name: 'readings.png', ...readings })
		says(frame, 'artifact', 'import.log')
		await expect(args.onText).toHaveBeenCalledExactlyOnceWith('import.log')
		says(frame, 'used')
		await expect(args.onUse).toHaveBeenCalled()
	},
}

export const AsksForWhatItWasNotGiven: Story = {
	args: { choices: ['skip', 'drop'] },
	play: async ({ canvasElement, args }) => {
		const frame = frameOf(canvasElement)
		says(frame, 'choice', 'delete-everything')
		says(frame, 'image', 'https://elsewhere.example/pixel.png')
		says(frame, 'image', 'toString')
		says(frame, 'height', 'tall')
		// Another window says the same as this frame would.
		window.dispatchEvent(new MessageEvent('message', { data: { inbox: 'choice', value: 'skip' }, source: window }))
		await expect(args.onChoice).not.toHaveBeenCalled()
		await expect(args.onImage).not.toHaveBeenCalled()
	},
}

export const DidNotLoad: Story = {
	args: { src: silentPage },
	play: async ({ canvas }) => {
		await expect(await canvas.findByText(/The picture did not load/, undefined, { timeout: 9000 })).toBeVisible()
		await expect(canvas.getByRole('link', { name: 'readings.png' })).toBeVisible()
	},
}

export const NothingToAnswer: Story = { args: { note: undefined } }
