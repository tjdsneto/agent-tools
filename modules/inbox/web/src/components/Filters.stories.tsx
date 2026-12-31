import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fn, userEvent } from 'storybook/test'
import { filterFields } from '../stories/madeUpEntry'
import { Filters, type FiltersProps } from './Filters'

function Kept(props: FiltersProps) {
	const [fields, setFields] = useState(props.fields)
	return (
		<Filters
			{...props}
			fields={fields}
			onChange={(key, value) => {
				setFields(fields.map((field) => (field.key === key ? { ...field, value } : field)))
				props.onChange(key, value)
			}}
		/>
	)
}

const meta = {
	component: Filters,
	render: (args) => <Kept {...args} />,
	args: { fields: filterFields, on: 0, onChange: fn(), onClear: fn() },
	decorators: [
		(Story) => (
			<div style={{ display: 'flex', justifyContent: 'flex-end', minHeight: 520 }}>
				<div>
					<Story />
				</div>
			</div>
		),
	],
} satisfies Meta<typeof Filters>

export default meta
type Story = StoryObj<typeof meta>

export const Closed: Story = {}

export const Open: Story = {
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Filters' }))
		await userEvent.selectOptions(canvas.getByRole('combobox', { name: 'Engine' }), 'codex')
		await expect(args.onChange).toHaveBeenLastCalledWith('engine', 'codex')
	},
}

export const TwoOn: Story = {
	args: { on: 2, fields: filterFields.map((field) => ({ ...field, value: { kind: 'post', engine: 'codex' }[field.key] ?? field.value })) },
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('button', { name: 'Filters, 2 on' }))
		await userEvent.click(canvas.getByRole('button', { name: 'Clear' }))
		await expect(args.onClear).toHaveBeenCalledOnce()
	},
}
