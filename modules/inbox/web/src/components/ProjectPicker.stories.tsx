import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fn, userEvent } from 'storybook/test'
import { ProjectPicker, type ProjectPickerProps } from './ProjectPicker'

function Kept(props: ProjectPickerProps) {
	const [value, setValue] = useState(props.value)
	return (
		<ProjectPicker
			{...props}
			value={value}
			onChange={(key) => {
				setValue(key)
				props.onChange(key)
			}}
		/>
	)
}

const meta = {
	component: ProjectPicker,
	render: (args) => <Kept {...args} />,
	args: {
		projects: [
			{ key: 'bookshop', name: 'bookshop', registered: true },
			{ key: 'weather', name: 'weather-app', registered: true },
			{ key: '/tmp/try-out', name: 'try-out', registered: false },
		],
		value: null,
		onChange: fn(),
	},
} satisfies Meta<typeof ProjectPicker>

export default meta
type Story = StoryObj<typeof meta>

export const All: Story = {
	play: async ({ canvas, args }) => {
		const picker = canvas.getByRole('combobox', { name: 'Project' })
		await userEvent.selectOptions(picker, 'weather-app')
		await expect(args.onChange).toHaveBeenLastCalledWith('weather')
		await userEvent.selectOptions(picker, 'All projects')
		await expect(args.onChange).toHaveBeenLastCalledWith(null)
	},
}

export const OnePicked: Story = { args: { value: 'weather' } }

export const LongName: Story = { args: { projects: [{ key: 'long', name: 'weather-app-station-firmware-for-the-north', registered: true }], value: 'long' } }
