import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent } from 'storybook/test'
import { picture } from '../stories/madeUpEntry'
import { FilesShown, type ShownFile } from './FilesShown'

const image: ShownFile = { name: 'readings.png', kind: 'image', url: picture(), size: 48213 }
const log: ShownFile = { name: 'import.log', kind: 'text', url: '#log', size: 20480 }

const meta = {
	component: FilesShown,
	args: { files: [image, log], onImage: fn(), onText: fn() },
} satisfies Meta<typeof FilesShown>

export default meta
type Story = StoryObj<typeof meta>

export const PictureAndText: Story = {
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('link', { name: 'readings.png' }))
		await expect(args.onImage).toHaveBeenCalledWith(image)
		await userEvent.click(canvas.getByRole('button', { name: 'import.log 20.0 KB' }))
		await expect(args.onText).toHaveBeenCalledWith(log)
	},
}

export const TallPicture: Story = { args: { files: [{ ...image, url: picture(390, 1400), name: 'the-whole-page-on-a-phone.png' }] } }

export const ClipAndSound: Story = {
	args: {
		files: [
			{ name: 'the-chart-loads.mp4', kind: 'video', url: '' },
			{ name: 'alarm.mp3', kind: 'audio', url: '' },
		],
	},
}

export const OnlyLinks: Story = {
	args: {
		files: [
			log,
			{ name: 'every-reading-of-the-three-nights-with-the-station-that-sent-it-and-the-hour-it-came.csv', kind: 'text', url: '#csv', size: 4_812_000 },
			{ name: 'walkthrough', kind: 'embed', url: '#video', provider: 'YouTube' },
		],
	},
}
