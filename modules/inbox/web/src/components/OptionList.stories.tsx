import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fn, userEvent } from 'storybook/test'
import { importOptions, stationsToMove } from '../stories/madeUp'
import { OptionList, type OptionListProps } from './OptionList'

function WithPicks(props: OptionListProps) {
	const [picks, setPicks] = useState(props.picks)
	return (
		<OptionList
			{...props}
			picks={picks}
			onPicksChange={(next) => {
				setPicks(next)
				props.onPicksChange(next)
			}}
		/>
	)
}

const meta = {
	component: OptionList,
	args: { id: 'made-up', pick: 'one', options: importOptions, picks: [], onPicksChange: fn() },
	render: (args) => <WithPicks {...args} />,
	decorators: [
		(Story) => (
			<fieldset style={{ minWidth: 0, margin: 0, padding: 0, border: 0 }}>
				<legend className="sr-only">Your answer</legend>
				<Story />
			</fieldset>
		),
	],
} satisfies Meta<typeof OptionList>

export default meta
type Story = StoryObj<typeof meta>

export const One: Story = { args: { picks: ['drop'] } }

export const Several: Story = { args: { pick: 'several', options: 'options' in stationsToMove ? stationsToMove.options : [], picks: ['north', 'lake'] } }

export const Locked: Story = {
	args: { ...Several.args },
	decorators: [
		(Story) => (
			<fieldset disabled style={{ minWidth: 0, margin: 0, padding: 0, border: 0 }}>
				<legend className="sr-only">Your answer</legend>
				<Story />
			</fieldset>
		),
	],
}

// Tab goes through each box, and Space ticks and unticks it.
export const KeyboardSeveral: Story = {
	args: { ...Several.args },
	play: async ({ canvas, args }) => {
		await userEvent.tab()
		await expect(canvas.getByRole('checkbox', { name: 'North harbour Recommended' })).toHaveFocus()
		await userEvent.keyboard(' ')
		await expect(args.onPicksChange).toHaveBeenLastCalledWith(['lake'])
		await userEvent.tab()
		await userEvent.keyboard(' ')
		await expect(args.onPicksChange).toHaveBeenLastCalledWith(['lake', 'hill'])
	},
}
