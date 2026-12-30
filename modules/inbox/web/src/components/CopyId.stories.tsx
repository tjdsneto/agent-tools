import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, mocked, spyOn, userEvent, waitFor } from 'storybook/test'
import { CopyId } from './CopyId'

const meta = {
	component: CopyId,
	args: { id: 'wx-q31' },
	beforeEach: () => {
		spyOn(navigator.clipboard, 'writeText').mockResolvedValue()
		spyOn(document, 'execCommand').mockReturnValue(true)
	},
} satisfies Meta<typeof CopyId>

export default meta
type Story = StoryObj<typeof meta>

export const Rest: Story = {}

export const Copied: Story = {
	play: async ({ canvas }) => {
		const button = canvas.getByRole('button', { name: 'Copy wx-q31' })
		const width = button.offsetWidth
		await userEvent.click(button)
		await expect(navigator.clipboard.writeText).toHaveBeenCalledWith('wx-q31')
		await expect(canvas.getByRole('status')).toHaveTextContent('wx-q31 copied')
		await expect(button.offsetWidth).toBe(width)
		await waitFor(() => expect(canvas.getByRole('status')).toBeEmptyDOMElement(), { timeout: 3000 })
	},
}

// A plain http address has no clipboard API: it copies the older way, and the button keeps the focus.
export const WithoutClipboard: Story = {
	play: async ({ canvas }) => {
		mocked(navigator.clipboard.writeText).mockRejectedValue(new Error('not allowed'))
		const button = canvas.getByRole('button')
		await userEvent.click(button)
		await expect(document.execCommand).toHaveBeenCalledWith('copy')
		await expect(canvas.getByRole('status')).toHaveTextContent('wx-q31 copied')
		await expect(button).toHaveFocus()
	},
}

export const Failed: Story = {
	play: async ({ canvas }) => {
		mocked(navigator.clipboard.writeText).mockRejectedValue(new Error('not allowed'))
		mocked(document.execCommand).mockReturnValue(false)
		await userEvent.click(canvas.getByRole('button'))
		await expect(canvas.getByRole('status')).toHaveTextContent('wx-q31 could not be copied')
	},
}
