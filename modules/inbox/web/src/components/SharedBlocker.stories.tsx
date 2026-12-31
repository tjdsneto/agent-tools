import type { Meta, StoryObj } from '@storybook/react-vite'
import { SharedBlocker } from './SharedBlocker'

const questions = [
	{ id: 'wx-q31', task: '0140', title: 'How should the nightly import handle rows it has already stored?', href: '#wx-q31' },
	{ id: 'wx-q33', task: '0143', title: 'Load the three missing nights now?', href: '#wx-q33' },
	{ id: 'wx-q36', task: '0151', title: 'Send the monthly report with a hole in it?', href: '#wx-q36' },
]

const meta = { component: SharedBlocker, args: { name: 'nightly-import-stops', questions } } satisfies Meta<typeof SharedBlocker>

export default meta
type Story = StoryObj<typeof meta>

export const Several: Story = {}

export const OneOther: Story = { args: { questions: questions.slice(0, 2) } }
