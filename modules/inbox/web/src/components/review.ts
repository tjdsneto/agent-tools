// How an entry read, as it is kept. The values are the ones the Inbox stores.

export const verdicts = { worked: 'Funcionou sozinha', mixed: 'Mais ou menos', failed: 'Não funcionou' }

export const reviewTags: Record<string, string> = {
	context: 'Faltou contexto',
	digest: 'Difícil de digerir',
	'visual-missing': 'Faltou imagem, vídeo ou interação',
	'visual-noise': 'O visual atrapalhou',
	channel: 'Canal errado',
}

export type Review = { verdict: keyof typeof verdicts | null; tags: string[]; note: string }

export const noReview: Review = { verdict: null, tags: [], note: '' }

// The line the page shows once a review is saved.
export function savedReview({ verdict, note }: Review): string | null {
	if (!verdict) return null
	return `Última revisão: ${verdicts[verdict]}${note.trim() ? ` — ${note.trim()}` : ''}`
}
