import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, fn, userEvent } from 'storybook/test'
import { EntryProblem } from './EntryProblem'

const meta = { component: EntryProblem } satisfies Meta<typeof EntryProblem>

export default meta
type Story = StoryObj<typeof meta>

export const Missing: Story = { args: { is: 'missing', id: 'wx-q99', back: '#list' } }

const retry = fn()

export const Failed: Story = {
	args: { is: 'failed', onRetry: retry },
	play: async ({ canvas }) => {
		await expect(canvas.getByRole('heading')).toHaveFocus()
		await userEvent.click(canvas.getByRole('button', { name: 'Try again' }))
		await expect(retry).toHaveBeenCalled()
	},
}

export const FailedWithAReason: Story = { args: { is: 'failed', why: 'The database is not reachable (503).', onRetry: retry } }

export const Retrying: Story = { args: { is: 'failed', onRetry: retry, retrying: true } }
