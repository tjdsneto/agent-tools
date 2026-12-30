import { ClockIcon, HarnessIcon, PersonIcon } from '../icons'
import styles from './SessionChip.module.css'

export type Session = {
	// Attended: someone was in the chat. Autopilot: nobody was. Left out when the Inbox does not know.
	mode?: 'attended' | 'autopilot'
	// claude, codex, cursor…
	harness?: string
	// The session's page in the Agent Registry. A script has none.
	href?: string
}

const modes = {
	attended: { word: 'Attended', Icon: PersonIcon },
	autopilot: { word: 'Autopilot', Icon: ClockIcon },
}

const harnesses: Record<string, string> = { claude: 'Claude Code', codex: 'Codex', cursor: 'Cursor' }

// Who asked, in two icons. The words are in its name and its tooltip, and the rest is one click away.
export function SessionChip({ mode, harness, href }: Session) {
	if (!mode && !harness) return null
	const Mode = mode && modes[mode].Icon
	const words = [mode && modes[mode].word, harness && (harnesses[harness.toLowerCase()] ?? harness)].filter(Boolean).join(', ')
	const icons = (
		<>
			{Mode && <Mode />}
			{harness && <HarnessIcon harness={harness} />}
		</>
	)
	if (!href) {
		return (
			<span className={styles.chip} role="img" aria-label={words} title={words}>
				{icons}
			</span>
		)
	}
	return (
		<a
			className={`${styles.chip} ${styles.link}`}
			href={href}
			target="_blank"
			rel="noopener"
			aria-label={`${words}: open the session in the Agent Registry`}
			title={`${words}. Open in the Agent Registry`}
		>
			{icons}
		</a>
	)
}
