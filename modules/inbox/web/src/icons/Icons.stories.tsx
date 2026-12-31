import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, within } from 'storybook/test'
import { harnessNames } from '../components/harnessNames'
import { SessionChip, type Session } from '../components/SessionChip'
import {
	CheckIcon,
	ChevronIcon,
	CopyIcon,
	DocumentIcon,
	FilterIcon,
	HarnessIcon,
	ListIcon,
	MoreIcon,
	NobodyIcon,
	OpenIcon,
	PersonIcon,
	RobotIcon,
	SpeechIcon,
	ThumbIcon,
	Ticks,
} from '.'
import styles from './Icons.stories.module.css'

const meta = { title: 'Icons' } satisfies Meta

export default meta
type Story = StoryObj<typeof meta>

const href = 'http://127.0.0.1:8765/session/made-up-1'

const ways: { mode: NonNullable<Session['mode']>; word: string; Icon: () => React.JSX.Element; what: string }[] = [
	{ mode: 'attended', word: 'Attended', Icon: PersonIcon, what: 'Someone was in the chat.' },
	{ mode: 'unattended', word: 'Unattended', Icon: NobodyIcon, what: 'Nobody was in the chat.' },
	{ mode: 'autopilot', word: 'Autopilot', Icon: RobotIcon, what: 'The ana daemon started it. The agent is named beside it.' },
]

// Everything that says who asked: each way a session runs, and each harness by its logo, its name and
// its id in the data, with the chips they make. A harness added to the names shows up here by itself.
export const WhoAsked: Story = {
	render: () => (
		<div className={styles.page}>
			<section>
				<h2>How it was running</h2>
				<ul className={styles.list}>
					{ways.map(({ mode, word, Icon, what }) => (
						<li key={mode}>
							<span className={styles.drawing}>
								<Icon />
							</span>
							<strong>{word}</strong>
							<span className={styles.what}>{what}</span>
						</li>
					))}
				</ul>
			</section>
			<section>
				<h2>What it runs in</h2>
				<ul className={styles.list} data-testid="harnesses">
					{[...Object.entries(harnessNames), ['another', 'Any other'] as const].map(([id, name]) => (
						<li key={id}>
							<span className={styles.drawing}>
								<HarnessIcon harness={id} />
							</span>
							<span className={styles.names}>
								<strong>{name}</strong>
								{id === 'another' ? <span className={styles.what}>No logo of its own</span> : <code>{id}</code>}
							</span>
							<span className={styles.chips}>
								{ways.map(({ mode }) => (
									<SessionChip key={mode} name={mode === 'autopilot' ? 'worker' : undefined} mode={mode} harness={id} href={href} />
								))}
							</span>
						</li>
					))}
				</ul>
			</section>
		</div>
	),
	play: async ({ canvas }) => {
		const rows = within(canvas.getByTestId('harnesses')).getAllByRole('listitem')
		await expect(rows).toHaveLength(Object.keys(harnessNames).length + 1)
		// Each way of running has one drawing, and it is not another's. The word in the list is the chip's.
		for (const [at, { word }] of ways.entries()) {
			const chips = rows.map((row) => within(row).getAllByRole('link')[at])
			await expect(new Set(chips.map((chip) => chip.querySelector('svg')?.innerHTML)).size).toBe(1)
			for (const chip of chips) await expect(chip.getAttribute('aria-label')?.split(/, |: /)).toContain(word)
		}
		await expect(new Set(within(rows[0]).getAllByRole('link').map((chip) => chip.querySelector('svg')?.innerHTML)).size).toBe(3)
		// Every harness in the names has a logo of its own. Only the one that is not there has the drawing for any AI.
		await expect(rows.map((row) => row.querySelector('[data-generic]') !== null)).toEqual([...Object.keys(harnessNames).map(() => false), true])
	},
}

const others = {
	Copy: <CopyIcon />,
	Check: <CheckIcon />,
	Speech: <SpeechIcon />,
	Document: <DocumentIcon />,
	'Chevron, left': <ChevronIcon to="left" />,
	'Chevron, right': <ChevronIcon to="right" />,
	'Chevron, down': <ChevronIcon to="down" />,
	List: <ListIcon />,
	Filter: <FilterIcon />,
	More: <MoreIcon />,
	Open: <OpenIcon />,
	'Thumb, up': <ThumbIcon />,
	'Thumb, down': <ThumbIcon down />,
	'Ticks, sent': <Ticks />,
	'Ticks, delivered': <Ticks both />,
}

// The rest of the icons, on buttons, links and states. They take the colour of the text.
export const Interface: Story = {
	render: () => (
		<ul className={styles.grid}>
			{Object.entries(others).map(([name, icon]) => (
				<li key={name}>
					{icon}
					{name}
				</li>
			))}
		</ul>
	),
}
