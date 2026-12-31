import type { ReactNode } from 'react'

export { HarnessIcon } from './HarnessIcon'

// Drawn on a 16 px grid with one line weight. They take the colour and the size of the text beside
// them, and say nothing on their own: whoever uses one names it.
function Line({ children }: { children: ReactNode }) {
	return (
		<svg viewBox="0 0 16 16" width="1em" height="1em" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
			{children}
		</svg>
	)
}

export function PersonIcon() {
	return (
		<Line>
			<circle cx="8" cy="5" r="2.5" />
			<path d="M3 14v-1a5 5 0 0 1 10 0v1" />
		</Line>
	)
}

// The same person, struck through: nobody was there.
export function NobodyIcon() {
	return (
		<Line>
			<circle cx="8.5" cy="4.5" r="2.25" />
			<path d="M3.5 14v-1a5 5 0 0 1 .7-2.6M7.9 8a5 5 0 0 1 5.6 5v1M2 5l9.5 9.5" />
		</Line>
	)
}

export function RobotIcon() {
	return (
		<Line>
			<rect x="3.5" y="5" width="9" height="8" rx="2.25" />
			<path d="M8 5V2.25M6.25 8.5v1M9.75 8.5v1M1.25 8.25v2M14.75 8.25v2" />
		</Line>
	)
}

export function CopyIcon() {
	return (
		<Line>
			<rect x="5.5" y="5.5" width="8.5" height="8.5" rx="2" />
			<path d="M10.5 5.5V4a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v4.5a2 2 0 0 0 2 2h1.5" />
		</Line>
	)
}

export function CheckIcon() {
	return (
		<Line>
			<path d="m3 8.5 3.25 3.25L13 5" />
		</Line>
	)
}

export function SpeechIcon() {
	return (
		<Line>
			<path d="M4.5 2.5h7a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2H8l-3.5 3v-3a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2Z" />
		</Line>
	)
}

export function DocumentIcon() {
	return (
		<Line>
			<path d="M4 2h5l3.5 3.5V14H4Z" />
			<path d="M6.5 8h3.5M6.5 11h3.5" />
		</Line>
	)
}

export function ChevronIcon({ to }: { to: 'left' | 'right' | 'down' }) {
	return (
		<Line>
			<path d={{ left: 'M10 3.5 5.5 8l4.5 4.5', right: 'M6 3.5 10.5 8 6 12.5', down: 'M3.5 6 8 10.5 12.5 6' }[to]} />
		</Line>
	)
}

export function ListIcon() {
	return (
		<Line>
			<path d="M2.5 4h11M2.5 8h11M2.5 12h11" />
		</Line>
	)
}

export function FilterIcon() {
	return (
		<Line>
			<path d="M2.5 4.5h11M4.75 8h6.5M6.75 11.5h2.5" />
		</Line>
	)
}

export function MoreIcon() {
	return (
		<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true">
			<circle cx="3.25" cy="8" r="1.35" />
			<circle cx="8" cy="8" r="1.35" />
			<circle cx="12.75" cy="8" r="1.35" />
		</svg>
	)
}

// The link opens somewhere else.
export function OpenIcon() {
	return (
		<Line>
			<path d="M6.5 3.25H3.25v9.5h9.5V9.5" />
			<path d="M9 2.75h4.25V7M13.25 2.75 7.5 8.5" />
		</Line>
	)
}

export function ThumbIcon({ down }: { down?: boolean }) {
	return (
		<svg
			viewBox="0 0 20 20"
			width="1em"
			height="1em"
			fill="none"
			stroke="currentColor"
			strokeWidth="1.6"
			strokeLinecap="round"
			strokeLinejoin="round"
			aria-hidden="true"
			style={down ? { transform: 'rotate(180deg)' } : undefined}
		>
			<path d="M6.2 8.6v8H3.4v-8zM6.2 8.6l3.3-5.8c1.2 0 2 .9 2 2.1v2.9h4a1.5 1.5 0 0 1 1.5 1.8l-1.1 5.7a1.6 1.6 0 0 1-1.6 1.3H6.2" />
		</svg>
	)
}

// One tick: the Inbox has the answer. Two: the session has it.
export function Ticks({ both }: { both?: boolean }) {
	return (
		<svg viewBox="0 0 17 16" width="17" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
			<path d="M1.5 8.5 5 12 11.5 4.5" />
			{both && <path d="M7.5 11 8.5 12 15 4.5" />}
		</svg>
	)
}
