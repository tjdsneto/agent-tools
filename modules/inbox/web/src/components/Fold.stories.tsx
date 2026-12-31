import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fn, userEvent } from 'storybook/test'
import { context, detail, digest } from '../stories/madeUpEntry'
import { Fold, type FoldProps } from './Fold'

function Kept(props: FoldProps) {
	const [open, setOpen] = useState(props.open)
	return (
		<Fold
			{...props}
			open={open}
			onOpenChange={(next) => {
				setOpen(next)
				props.onOpenChange(next)
			}}
		/>
	)
}

const meta = {
	component: Fold,
	render: (args) => <Kept {...args} />,
	args: { label: 'Remember the context', context, detail, open: false, onOpenChange: fn() },
} satisfies Meta<typeof Fold>

export default meta
type Story = StoryObj<typeof meta>

export const Closed: Story = {
	play: async ({ canvas, args }) => {
		canvas.getByText('Remember the context').focus()
		await userEvent.click(canvas.getByText('Remember the context'))
		await expect(await canvas.findByText(/copies every station/)).toBeVisible()
		await expect(args.onOpenChange).toHaveBeenLastCalledWith(true)
		await userEvent.click(canvas.getByText('Remember the context'))
		await expect(args.onOpenChange).toHaveBeenLastCalledWith(false)
	},
}

export const Open: Story = { args: { open: true } }

export const ContextOnly: Story = { args: { open: true, detail: null } }

export const FullReport: Story = { args: { label: 'Full report', open: true, context: null, detail: detail + digest } }
