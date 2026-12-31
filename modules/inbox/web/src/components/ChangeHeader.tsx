import { Notice } from './Notice'
import styles from './ChangeHeader.module.css'

export type ChangeHeaderProps = {
	// The task the change is for.
	item?: { id: string; title: string; url?: string | null; filed?: string | null } | null
	branch: string
	target: string
	// The folder it was made in. `openUrl` opens it in `editor`; without one the folder is gone.
	worktree?: { path: string; openUrl?: string | null; editor: string } | null
	size?: { commits: number; files: number; added: number; removed: number } | null
	// What the repository no longer has, so there is no diff to show.
	gone?: { what: string; name: string; repo: string } | null
}

const many = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

// The change an entry asks to review: its task, its branch and how big it is.
export function ChangeHeader({ item, branch, target, worktree, size, gone }: ChangeHeaderProps) {
	const task = item && `${item.id} · ${item.title}`
	return (
		<section className={styles.change} aria-label="Change under review">
			{item && (
				<p className={styles.item}>
					{item.url ? (
						<a href={item.url} target="_blank" rel="noopener">
							{task}
						</a>
					) : (
						task
					)}
					{item.filed && <span> · filed {item.filed}</span>}
				</p>
			)}
			<p>
				<code>{branch}</code> → <code>{target}</code>
			</p>
			{worktree && (
				<p className={styles.tree}>
					<code>{worktree.path}</code>
					{worktree.openUrl ? (
						<a className={styles.open} href={worktree.openUrl}>
							Open in {worktree.editor}
						</a>
					) : (
						<span>(removed)</span>
					)}
				</p>
			)}
			{size && (
				<p className={styles.size}>
					{many(size.commits, 'commit')} · {many(size.files, 'file')} · <span className={styles.added}>+{size.added}</span> <span className={styles.removed}>−{size.removed}</span>
				</p>
			)}
			{gone && (
				<Notice tone="amber">
					The {gone.what} <code>{gone.name}</code> is no longer in {gone.repo}, so the diff can’t be shown.
				</Notice>
			)}
		</section>
	)
}
