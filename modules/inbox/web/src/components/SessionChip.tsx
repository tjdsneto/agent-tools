import { HarnessIcon, NobodyIcon, PersonIcon, RobotIcon } from '../icons'
import styles from './SessionChip.module.css'

export type Session = {
	// The agent or the script that asked, by its name in the project. Somebody's chat has none.
	name?: string
	// Attended: someone was in the chat. Unattended: nobody was. Autopilot: nobody was, and the ana daemon
	// started it. Left out when the Inbox does not know.
	mode?: 'attended' | 'unattended' | 'autopilot'
	// claude, codex, cursor…
	harness?: string
	// The session's page in the Agent Registry. A script has none.
	href?: string
	// More about it, each a short line: its title, what it was working on, when it was last seen.
	details?: string[]
}

const modes = {
	attended: { word: 'Attended', Icon: PersonIcon },
	unattended: { word: 'Unattended', Icon: NobodyIcon },
	autopilot: { word: 'Autopilot', Icon: RobotIcon },
}

const harnesses: Record<string, string> = { agy: 'Antigravity', claude: 'Claude Code', codex: 'Codex', cursor: 'Cursor', deepseek: 'DeepSeek', hermes: 'Hermes' }

// Who asked: how it was running, its name, and what it runs in. The words for the icons are in the
// chip's own name and its tooltip, and the rest is one click away.
export function SessionChip({ name, mode, harness, href, details = [] }: Session) {
	if (!name && !mode && !harness) return null
	const { word, Icon } = mode ? modes[mode] : {}
	const words = [
		name,
		// The autopilot itself can be the one that asked, and is named once.
		word?.toLowerCase() !== name?.toLowerCase() && word,
		harness && (harnesses[harness.toLowerCase()] ?? harness),
	]
		.filter(Boolean)
		.join(', ')
	const shown = (
		<>
			{Icon && <Icon />}
			{name && <span className={styles.name}>{name}</span>}
			{harness && (
				<span className={styles.harness}>
					<HarnessIcon harness={harness} />
				</span>
			)}
		</>
	)
	if (!href) {
		return (
			<span className={styles.chip} role="img" aria-label={[words, ...details].join('. ')} title={[words, ...details].join('\n')}>
				{shown}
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
			{shown}
		</a>
	)
}
