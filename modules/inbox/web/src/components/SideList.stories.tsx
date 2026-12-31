import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState, type ReactNode } from 'react'
import { expect, fireEvent, fn, userEvent } from 'storybook/test'
import { nightlyImport, stationNames, toAnswer } from '../stories/madeUp'
import { Button } from './Button'
import { FeedRow } from './FeedRow'
import { SideList, SideLoading, SideNote, type SideListProps } from './SideList'

const rows = (
	<ul>
		{toAnswer.map((row) => (
			<FeedRow key={row.id} {...row} current={row.id === nightlyImport.id} />
		))}
	</ul>
)

function Kept(props: SideListProps) {
	const [width, setWidth] = useState(props.width)
	return (
		<div style={{ display: 'flex', overflow: 'clip', margin: '-20px calc(-1 * var(--gutter)) -48px' }}>
			<SideList
				{...props}
				width={width}
				onWidthChange={(next) => {
					setWidth(next)
					props.onWidthChange(next)
				}}
			/>
			<p style={{ padding: 16 }}>The entry is here.</p>
		</div>
	)
}

const meta = {
	component: SideList,
	render: (args) => <Kept {...args} />,
	args: { as: 'column', current: nightlyImport.id, width: 300, onWidthChange: fn(), onClose: fn(), children: rows },
} satisfies Meta<typeof SideList>

export default meta
type Story = StoryObj<typeof meta>

export const Column: Story = {
	play: async ({ canvas, args }) => {
		const edge = canvas.getByRole('separator', { name: 'Resize list' })
		edge.focus()
		await userEvent.keyboard('{ArrowRight}{ArrowRight}')
		await expect(edge).toHaveAttribute('aria-valuenow', '340')
		await userEvent.keyboard('{Home}{ArrowLeft}')
		await expect(edge).toHaveAttribute('aria-valuenow', '220')
		await userEvent.dblClick(edge)
		await expect(args.onWidthChange).toHaveBeenLastCalledWith(300)
	},
}

export const WideColumn: Story = { args: { width: 480 } }

function Opened(props: SideListProps) {
	const [open, setOpen] = useState(false)
	return (
		// The links lead nowhere from here.
		<div onClick={(event) => event.preventDefault()}>
			<Button onClick={() => setOpen(true)}>List</Button>
			{open && <SideList {...props} onClose={() => setOpen(false)} />}
		</div>
	)
}

export const Drawer: Story = {
	args: { as: 'drawer' },
	play: async ({ canvas }) => {
		// The focus starts on the entry that is open.
		await expect(canvas.getByRole('link', { name: nightlyImport.title })).toHaveFocus()
	},
}

export const DrawerClosed: Story = {
	args: { as: 'drawer' },
	render: (args) => <Opened {...args} />,
	play: async ({ canvas, canvasElement }) => {
		const button = canvas.getByRole('button', { name: 'List' })
		await userEvent.click(button)
		await userEvent.keyboard('{Escape}')
		await expect(canvas.queryByRole('navigation')).toBeNull()
		await expect(button).toHaveFocus()
		await userEvent.click(button)
		await fireEvent.click(canvasElement.querySelector('nav')!.previousElementSibling!)
		await expect(canvas.queryByRole('navigation')).toBeNull()
		await userEvent.click(button)
		await userEvent.click(canvas.getByRole('link', { current: 'page' }))
		await expect(canvas.queryByRole('navigation')).toBeNull()
	},
}

export const OnItsWay: Story = { args: { children: <SideLoading /> } }

export const NothingInIt: Story = {
	args: {
		children: (
			<SideNote>
				<p>Nothing in this list.</p>
			</SideNote>
		),
	},
}

export const DidNotLoad: Story = {
	args: {
		children: (
			<SideNote>
				<p>The list did not load.</p>
				<Button onClick={fn()}>Try again</Button>
			</SideNote>
		),
	},
}

const manyRows = (
	<ul>
		{Array.from({ length: 14 }, (_, index) => (
			<FeedRow key={index} {...stationNames} id={`wx-q${60 + index}`} />
		))}
		<FeedRow {...nightlyImport} id="last" current />
	</ul>
)

async function openRowIsInSight(canvas: Parameters<NonNullable<Story['play']>>[0]['canvas']) {
	const { bottom } = canvas.getByRole('link', { current: 'page' }).closest('li')!.getBoundingClientRect()
	await expect(bottom).toBeLessThanOrEqual(window.innerHeight + 1)
}

// More rows than fit: the open one is brought into sight.
export const LongList: Story = {
	args: { current: 'last', children: manyRows },
	play: ({ canvas }) => openRowIsInSight(canvas),
}

function Late(props: SideListProps) {
	const [rows, setRows] = useState<ReactNode>(<SideLoading />)
	return (
		<>
			<Kept {...props}>{rows}</Kept>
			<button type="button" hidden onClick={() => setRows(props.children)} />
		</>
	)
}

// The rows come after the list.
export const LongListLater: Story = {
	args: { current: 'last', children: manyRows },
	render: (args) => <Late {...args} />,
	play: async ({ canvas, canvasElement }) => {
		await fireEvent.click(canvasElement.querySelector('button[hidden]')!)
		await openRowIsInSight(canvas)
	},
}
