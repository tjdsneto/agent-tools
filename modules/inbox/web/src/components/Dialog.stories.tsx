import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fireEvent, fn, userEvent, within } from 'storybook/test'
import { Button } from './Button'
import { Dialog, type DialogProps } from './Dialog'

const meta = {
	component: Dialog,
	args: {
		title: 'Rename the station',
		hint: 'The charts use this name from tomorrow on.',
		submit: 'Rename',
		submitting: 'Renaming…',
		cancel: 'Cancel',
		onSubmit: fn(),
		onClose: fn(),
		children: (
			<label>
				Name <input type="text" defaultValue="North harbour" style={{ width: '100%', minHeight: 44, font: 'inherit' }} />
			</label>
		),
	},
} satisfies Meta<typeof Dialog>

export default meta
type Story = StoryObj<typeof meta>

export const Open: Story = {
	play: async ({ canvas, args }) => {
		await expect(canvas.getByRole('dialog', { name: 'Rename the station' })).toHaveAccessibleDescription('The charts use this name from tomorrow on.')
		// What the browser sends on Escape.
		await fireEvent(canvas.getByRole('dialog'), new Event('cancel', { cancelable: true }))
		await expect(args.onClose).toHaveBeenCalledOnce()
	},
}

export const Busy: Story = {
	args: { busy: true },
	play: async ({ canvas, args }) => {
		// What is on its way is not lost to a stray key.
		await fireEvent(canvas.getByRole('dialog'), new Event('cancel', { cancelable: true }))
		await userEvent.click(canvas.getByRole('button', { name: 'Renaming…' }))
		await expect(args.onClose).not.toHaveBeenCalled()
		await expect(args.onSubmit).not.toHaveBeenCalled()
	},
}

export const Failed: Story = { args: { failure: 'It was not renamed: the Inbox did not reply. Try again.' } }

function FromAButton(props: DialogProps) {
	const [open, setOpen] = useState(false)
	return (
		<>
			<Button onClick={() => setOpen(true)}>Rename…</Button>
			{open && <Dialog {...props} onClose={() => setOpen(false)} />}
		</>
	)
}

export const GivesTheFocusBack: Story = {
	render: (args) => <FromAButton {...args} />,
	play: async ({ canvas }) => {
		const button = canvas.getByRole('button', { name: 'Rename…' })
		await userEvent.click(button)
		const dialog = within(canvas.getByRole('dialog'))
		await userEvent.click(dialog.getByRole('button', { name: 'Cancel' }))
		await expect(canvas.queryByRole('dialog')).toBeNull()
		await expect(button).toHaveFocus()
	},
}
