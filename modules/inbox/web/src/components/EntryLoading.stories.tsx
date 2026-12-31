import type { Meta, StoryObj } from '@storybook/react-vite'
import { EntryLoading } from './EntryLoading'

const meta = { component: EntryLoading } satisfies Meta<typeof EntryLoading>

export default meta

export const Loading: StoryObj<typeof meta> = {}
