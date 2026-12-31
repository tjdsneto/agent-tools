import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fn, userEvent } from 'storybook/test'
import { longSummary, summary } from '../stories/madeUpEntry'
import { Summary, type SummaryProps } from './Summary'

function Kept(props: SummaryProps) {
	const [rating, setRating] = useState(props.rating)
	return (
		<Summary
			{...props}
			rating={rating}
			onRate={(next) => {
				setRating(next)
				props.onRate(next)
			}}
		/>
	)
}

const meta = {
	component: Summary,
	render: (args) => <Kept {...args} />,
	args: { html: summary, rating: null, onRate: fn() },
} satisfies Meta<typeof Summary>

export default meta
type Story = StoryObj<typeof meta>

export const NotRated: Story = {}

export const Rated: Story = {
	args: { rating: 'up' },
	play: async ({ canvas, args }) => {
		const [up, down] = canvas.getAllByRole('button')
		await expect(up).toHaveAttribute('aria-pressed', 'true')
		await userEvent.click(down)
		await expect(args.onRate).toHaveBeenLastCalledWith('down')
		await expect(up).toHaveAttribute('aria-pressed', 'false')
		// Pressing the one that is on takes it off.
		await userEvent.click(down)
		await expect(args.onRate).toHaveBeenLastCalledWith(null)
	},
}

export const VeryLong: Story = { args: { html: longSummary } }

export const OneWord: Story = { args: { html: '<p>Done.</p>' } }

export const NotSaved: Story = { args: { failure: 'Your rating was not saved. Try again.' } }
