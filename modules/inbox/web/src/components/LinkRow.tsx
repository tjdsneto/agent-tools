import { OpenIcon } from '../icons'
import styles from './LinkRow.module.css'

export type LinkRowProps = {
	// Each page to open, with what he does there.
	links: { label: string; url: string; note?: string | null }[]
	// The thing the entry is about, when it has no page to open.
	about?: string | null
}

// The pages an answer needs, right under the title, as buttons big enough for a thumb.
export function LinkRow({ links, about }: LinkRowProps) {
	return (
		<>
			{about && <p className={styles.about}>{about}</p>}
			{links.length > 0 && (
				<nav className={styles.links} aria-label="Links to open">
					{links.map(({ label, url, note }) => (
						<a key={url + label} href={url} target="_blank" rel="noopener">
							<span className={styles.label}>
								<b>{label}</b>
								<OpenIcon />
							</span>
							{note && <small>{note}</small>}
						</a>
					))}
				</nav>
			)}
		</>
	)
}
