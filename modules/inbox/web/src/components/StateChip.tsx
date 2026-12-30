import { Chip } from './Chip'

// What makes a question stand out from the others. An ordinary one has none.
export type StateChipProps = { is: 'urgent' } | { is: 'held'; until?: string } | { is: 'not-delivered' }

export function StateChip(state: StateChipProps) {
	switch (state.is) {
		case 'urgent':
			return <Chip tone="red">Urgent</Chip>
		case 'held':
			return (
				<Chip tone="amber" dot>
					{state.until ? `Held until ~${state.until}` : 'Held'}
				</Chip>
			)
		case 'not-delivered':
			return (
				<Chip tone="red" dot>
					Not delivered
				</Chip>
			)
	}
}
