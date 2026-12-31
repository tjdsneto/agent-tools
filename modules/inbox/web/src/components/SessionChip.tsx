import { ClockIcon, HarnessIcon, PersonIcon } from '../icons'
import styles from './SessionChip.module.css'

export type Session = {
	// Attended: someone was in the chat. Unattended: nobody was. Autopilot: nobody was, and the ana daemon
	// started it. Left out when the Inbox does not know.
	mode?: 'attended' | 'unattended' | 'autopilot'
	// claude, codex, cursor…
	harness?: string
	// The session's page in the Agent Registry. A script has none.
	href?: string
	// More about it, each a short line: its name, what it was working on, when it was last seen.
	details?: string[]
}

const modes = {
	attended: { word: 'Attended', Icon: PersonIcon },
	unattended: { word: 'Unattended', Icon: ClockIcon },
	autopilot: { word: 'Autopilot', Icon: ClockIcon },
}

const harnesses: Record<string, string> = { claude: 'Claude Code', codex: 'Codex', cursor: 'Cursor' }

// Who asked, in two icons. The words are in its name and its tooltip, and the rest is one click away.
export function SessionChip({ mode, harness, href, details = [] }: Session) {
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
			<span className={styles.chip} role="img" aria-label={[words, ...details].join('. ')} title={[words, ...details].join('\n')}>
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
			aria-description={details.join('. ') || undefined}
			title={[`${words}. Open in the Agent Registry`, ...details].join('\n')}
		>
			{icons}
		</a>
	)
}
