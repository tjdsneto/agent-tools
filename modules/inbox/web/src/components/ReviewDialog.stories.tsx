import type { Meta, StoryObj } from '@storybook/react-vite'
import { useState } from 'react'
import { expect, fn, userEvent } from 'storybook/test'
import { noReview } from './review'
import { ReviewDialog, type ReviewDialogProps } from './ReviewDialog'

function Kept(props: ReviewDialogProps) {
	const [review, setReview] = useState(props.review)
	return <ReviewDialog {...props} review={review} onReviewChange={setReview} />
}

const meta = {
	component: ReviewDialog,
	render: (args) => <Kept {...args} />,
	args: { review: noReview, onReviewChange: fn(), onSave: fn(), onClose: fn() },
} satisfies Meta<typeof ReviewDialog>

export default meta
type Story = StoryObj<typeof meta>

export const Empty: Story = {}

export const FilledIn: Story = {
	play: async ({ canvas, args }) => {
		await userEvent.click(canvas.getByRole('radio', { name: 'Mais ou menos' }))
		await userEvent.click(canvas.getByRole('checkbox', { name: 'Faltou contexto' }))
		await userEvent.type(canvas.getByRole('textbox'), 'Não diz o que é a importação noturna.')
		await userEvent.click(canvas.getByRole('button', { name: 'Salvar' }))
		await expect(args.onSave).toHaveBeenCalledOnce()
	},
}

export const SavedBefore: Story = { args: { review: { verdict: 'worked', tags: ['visual-noise'], note: 'O gráfico repete a tabela.' } } }

export const Failed: Story = { args: { review: { verdict: 'failed', tags: [], note: '' }, failure: 'A revisão não foi salva: o Inbox não respondeu. Tente de novo.' } }
