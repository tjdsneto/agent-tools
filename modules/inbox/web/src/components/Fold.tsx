import { ChevronIcon } from '../icons'
import { Markdown, type MarkdownProps } from './Markdown'
import styles from './Fold.module.css'

export type FoldProps = Omit<MarkdownProps, 'html' | 'onPanel'> & {
	label: string
	// The background first, then what is deeper.
	context?: string | null
	detail?: string | null
	open: boolean
	onOpenChange: (open: boolean) => void
}

// The page's only fold: what helps to remember, and nothing an answer depends on.
export function Fold({ label, context, detail, open, onOpenChange, ...files }: FoldProps) {
	return (
		<details className={styles.fold} open={open} onToggle={(event) => event.currentTarget.open !== open && onOpenChange(event.currentTarget.open)}>
			<summary>
				<ChevronIcon to="right" />
				{label}
			</summary>
			{[context, detail].map((html, index) => html && <Markdown key={index} html={html} {...files} />)}
		</details>
	)
}
