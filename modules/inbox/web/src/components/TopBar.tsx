import { CheckIcon, ChevronIcon, ListIcon, MoreIcon } from '../icons'
import { Filters, type FiltersProps } from './Filters'
import { MenuButton, type MenuItem } from './MenuButton'
import { ProjectPicker, type ProjectPickerProps } from './ProjectPicker'
import { ViewTabs, type ViewTab } from './ViewTabs'
import pill from './pill.module.css'
import styles from './TopBar.module.css'

export type TopBarProps = {
	// The list the entry was opened from.
	back: string
	picker?: ProjectPickerProps
	tabs: ViewTab[]
	filters?: FiltersProps
	// The list beside the entry, or over it on a narrow screen.
	list?: { open: boolean; onToggle: () => void }
	// What the "…" menu holds. With nothing in it there is no menu.
	more?: MenuItem[]
	// The entry after this one, or the list again when it is the last. Left out until the list is here.
	next?: { href: string; last?: boolean }
}

// The bar over an entry: the way back, the views, and what to do with the list and the entry.
export function TopBar({ back, picker, tabs, filters, list, more = [], next }: TopBarProps) {
	return (
		<header className={styles.bar}>
			<div className={styles.lead}>
				<a className={styles.back} href={back}>
					<ChevronIcon to="left" />
					Inbox
				</a>
				{picker && (
					<div className={styles.picker}>
						<ProjectPicker {...picker} />
					</div>
				)}
			</div>
			<div className={styles.tabs}>
				<ViewTabs tabs={tabs} />
			</div>
			<div className={styles.tools}>
				{filters && <Filters {...filters} />}
				{list && (
					<button
						type="button"
						className={pill.pill}
						data-on={list.open || undefined}
						aria-label="List"
						aria-expanded={list.open}
						title={list.open ? 'Hide list (L)' : 'Show list (L)'}
						onClick={list.onToggle}
					>
						<ListIcon />
						<span className={styles.word}>List</span>
					</button>
				)}
				{more.length > 0 && <MenuButton label="More actions" className={pill.pill} face={<MoreIcon />} items={more} />}
				{next?.last && (
					<a className={pill.pill} href={next.href} title="Finish (J)">
						Finish
						<CheckIcon />
					</a>
				)}
				{next && !next.last && (
					<a className={pill.pill} href={next.href} rel="next" title="Next (J)">
						Next
						<ChevronIcon to="right" />
					</a>
				)}
				{/* Keeps the others where they are until it is known. */}
				{!next && (
					<span className={`${pill.pill} ${styles.unknown}`}>
						Next
						<ChevronIcon to="right" />
					</span>
				)}
			</div>
		</header>
	)
}
