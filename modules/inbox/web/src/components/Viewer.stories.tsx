import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fireEvent, fn, userEvent } from 'storybook/test'
import { picture } from '../stories/madeUpEntry'
import { ImageViewer, TextViewer } from './Viewer'

const meta = {
	component: ImageViewer,
	args: { image: { name: 'readings.png', url: picture(), size: 48213 }, onClose: fn() },
} satisfies Meta<typeof ImageViewer>

export default meta
type Story = StoryObj<typeof meta>

export const Picture: Story = {
	play: async ({ canvas, args }) => {
		await expect(canvas.getByRole('dialog', { name: 'readings.png' })).toBeVisible()
		// What the browser sends on Escape.
		await fireEvent(canvas.getByRole('dialog'), new Event('cancel', { cancelable: true }))
		await expect(args.onClose).toHaveBeenCalledOnce()
	},
}

// Fitted, its text would be too small to read, so it opens at its own size.
export const WidePicture: Story = {
	args: { image: { name: 'every-station.png', url: picture(3200, 1200), size: 1_880_000 } },
	play: async ({ canvas }) => {
		await userEvent.click(await canvas.findByRole('button', { name: 'Fit to the window' }))
		await expect(canvas.getByText('1.8 MB · Fitted · tap for actual size')).toBeVisible()
		await userEvent.click(canvas.getByRole('button', { name: 'Show actual size' }))
		await expect(canvas.getByText('1.8 MB · Actual size · tap to fit')).toBeVisible()
	},
}

export const PictureThatDidNotLoad: Story = {
	args: { image: { name: 'gone.png', url: 'data:image/png;base64,AAAA' } },
	play: async ({ canvas }) => {
		await expect(await canvas.findByText('The picture did not load. Try Open in new tab.')).toBeVisible()
		await expect(canvas.getByRole('link', { name: 'Open in new tab' })).toBeVisible()
	},
}

const log = Array.from({ length: 90 }, (_, row) => `02:00:${String(row % 60).padStart(2, '0')} stored reading ${row + 723} of 1204`).join('\n')

export const Text: Story = { render: () => <TextViewer name="import.log" size={log.length} text={log} onClose={fn()} /> }

export const TextOnItsWay: Story = { render: () => <TextViewer name="import.log" size={20480} onClose={fn()} /> }

export const StartOfALongText: Story = { render: () => <TextViewer name="import.log" size={4_812_000} shown={200_000} text={log} onClose={fn()} /> }

export const TextThatDidNotLoad: Story = { render: () => <TextViewer name="import.log" failure="Could not load the file (404)." onClose={fn()} /> }
