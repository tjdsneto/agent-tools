import { DocumentIcon, SpeechIcon } from '../icons'
import styles from './Avatar.module.css'

export type Project = {
	name: string
	// One letter, or two where two projects share the first.
	initials: string
	// An emoji or a picture the person gave the project, in place of the initials.
	emoji?: string
	picture?: string
}

type AvatarProps = {
	project: Project
	// Tells a question from a report. Only for a list that mixes them.
	kind?: 'question' | 'report'
	// Nothing can be done with the entry any more.
	faded?: boolean
	// Beside a line of text, and not a row's own mark.
	small?: boolean
}

const kinds = {
	question: { word: 'Question', Icon: SpeechIcon },
	report: { word: 'Report', Icon: DocumentIcon },
}

// The same project has the same colour everywhere: the sum of its name's bytes picks one of seven.
function tone(name: string): number {
	return new TextEncoder().encode(name).reduce((sum, byte) => sum + byte, 0) % 7
}

export function Avatar({ project, kind, faded, small }: AvatarProps) {
	const Kind = kind && kinds[kind].Icon
	const n = tone(project.name)
	const plain = project.emoji || project.picture || faded
	return (
		<span
			className={`${styles.avatar} ${small ? styles.small : ''} ${faded ? styles.faded : ''}`}
			style={plain ? undefined : { background: `var(--av${n}-t)`, color: `var(--av${n}-i)` }}
			{...(kind ? { role: 'img', 'aria-label': kinds[kind].word } : { 'aria-hidden': true })}
		>
			{project.picture ? <img src={project.picture} alt="" /> : (project.emoji ?? project.initials)}
			{Kind && (
				<i className={`${styles.kind} ${styles[kind]}`}>
					<Kind />
				</i>
			)}
		</span>
	)
}
