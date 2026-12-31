import type { ReactNode } from 'react'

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

export function ClockIcon() {
	return (
		<Line>
			<circle cx="8" cy="8" r="6" />
			<path d="M8 4.75V8l2.25 1.5" />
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

// The marks the Agent Registry shows for each harness.
const marks: Record<string, string> = {
	claude: 'm4.7144 15.9555 4.7174-2.6471.079-.2307-.079-.1275h-.2307l-.7893-.0486-2.6956-.0729-2.3375-.0971-2.2646-.1214-.5707-.1215-.5343-.7042.0546-.3522.4797-.3218.686.0608 1.5179.1032 2.2767.1578 1.6514.0972 2.4468.255h.3886l.0546-.1579-.1336-.0971-.1032-.0972L6.973 9.8356l-2.55-1.6879-1.3356-.9714-.7225-.4918-.3643-.4614-.1578-1.0078.6557-.7225.8803.0607.2246.0607.8925.686 1.9064 1.4754 2.4893 1.8336.3643.3035.1457-.1032.0182-.0728-.164-.2733-1.3539-2.4467-1.445-2.4893-.6435-1.032-.17-.6194c-.0607-.255-.1032-.4674-.1032-.7285L6.287.1335 6.6997 0l.9957.1336.419.3642.6192 1.4147 1.0018 2.2282 1.5543 3.0296.4553.8985.2429.8318.091.255h.1579v-.1457l.1275-1.706.2368-2.0947.2307-2.6957.0789-.7589.3764-.9107.7468-.4918.5828.2793.4797.686-.0668.4433-.2853 1.8517-.5586 2.9021-.3643 1.9429h.2125l.2429-.2429.9835-1.3053 1.6514-2.0643.7286-.8196.85-.9046.5464-.4311h1.0321l.759 1.1293-.34 1.1657-1.0625 1.3478-.8804 1.1414-1.2628 1.7-.7893 1.36.0729.1093.1882-.0183 2.8535-.607 1.5421-.2794 1.8396-.3157.8318.3886.091.3946-.3278.8075-1.967.4857-2.3072.4614-3.4364.8136-.0425.0304.0486.0607 1.5482.1457.6618.0364h1.621l3.0175.2247.7892.522.4736.6376-.079.4857-1.2142.6193-1.6393-.3886-3.825-.9107-1.3113-.3279h-.1822v.1093l1.0929 1.0686 2.0035 1.8092 2.5075 2.3314.1275.5768-.3218.4554-.34-.0486-2.2039-1.6575-.85-.7468-1.9246-1.621h-.1275v.17l.4432.6496 2.3436 3.5214.1214 1.0807-.17.3521-.6071.2125-.6679-.1214-1.3721-1.9246L14.38 17.959l-1.1414-1.9428-.1397.079-.674 7.2552-.3156.3703-.7286.2793-.6071-.4614-.3218-.7468.3218-1.4753.3886-1.9246.3157-1.53.2853-1.9004.17-.6314-.0121-.0425-.1397.0182-1.4328 1.9672-2.1796 2.9446-1.7243 1.8456-.4128.164-.7164-.3704.0667-.6618.4008-.5889 2.386-3.0357 1.4389-1.882.929-1.0868-.0062-.1579h-.0546l-6.3385 4.1164-1.1293.1457-.4857-.4554.0608-.7467.2307-.2429 1.9064-1.3114Z',
	codex: 'M22.2819 9.8211a5.9847 5.9847 0 0 0-.5157-4.9108 6.0462 6.0462 0 0 0-6.5098-2.9A6.0651 6.0651 0 0 0 4.9807 4.1818a5.9847 5.9847 0 0 0-3.9977 2.9 6.0462 6.0462 0 0 0 .7427 7.0966 5.98 5.98 0 0 0 .511 4.9107 6.051 6.051 0 0 0 6.5146 2.9001A5.9847 5.9847 0 0 0 13.2599 24a6.0557 6.0557 0 0 0 5.7718-4.2058 5.9894 5.9894 0 0 0 3.9977-2.9001 6.0557 6.0557 0 0 0-.7475-7.0729zm-9.022 12.6081a4.4755 4.4755 0 0 1-2.8764-1.0408l.1419-.0804 4.7783-2.7582a.7948.7948 0 0 0 .3927-.6813v-6.7369l2.02 1.1686a.071.071 0 0 1 .038.052v5.5826a4.504 4.504 0 0 1-4.4945 4.4944zm-9.6607-4.1254a4.4708 4.4708 0 0 1-.5346-3.0137l.142.0852 4.783 2.7582a.7712.7712 0 0 0 .7806 0l5.8428-3.3685v2.3324a.0804.0804 0 0 1-.0332.0615L9.74 19.9502a4.4992 4.4992 0 0 1-6.1408-1.6464zM2.3408 7.8956a4.485 4.485 0 0 1 2.3655-1.9728V11.6a.7664.7664 0 0 0 .3879.6765l5.8144 3.3543-2.0201 1.1685a.0757.0757 0 0 1-.071 0l-4.8303-2.7865A4.504 4.504 0 0 1 2.3408 7.872zm16.5963 3.8558L13.1038 8.364 15.1192 7.2a.0757.0757 0 0 1 .071 0l4.8303 2.7913a4.4944 4.4944 0 0 1-.6765 8.1042v-5.6772a.79.79 0 0 0-.407-.667zm2.0107-3.0231l-.142-.0852-4.7735-2.7818a.7759.7759 0 0 0-.7854 0L9.409 9.2297V6.8974a.0662.0662 0 0 1 .0284-.0615l4.8303-2.7866a4.4992 4.4992 0 0 1 6.6802 4.66zM8.3065 12.863l-2.02-1.1638a.0804.0804 0 0 1-.038-.0567V6.0742a4.4992 4.4992 0 0 1 7.3757-3.4537l-.142.0805L8.704 5.459a.7948.7948 0 0 0-.3927.6813zm1.0976-2.3654l2.602-1.4998 2.6069 1.4998v2.9994l-2.5974 1.4997-2.6067-1.4997Z',
	cursor: 'M11.503.131 1.891 5.678a.84.84 0 0 0-.42.726v11.188c0 .3.162.575.42.724l9.609 5.55a1 1 0 0 0 .998 0l9.61-5.55a.84.84 0 0 0 .42-.724V6.404a.84.84 0 0 0-.42-.726L12.497.131a1.01 1.01 0 0 0-.996 0M2.657 6.338h18.55c.263 0 .43.287.297.515L12.23 22.918c-.062.107-.229.064-.229-.06V12.335a.59.59 0 0 0-.295-.51l-9.11-5.257c-.109-.063-.064-.23.061-.23',
}

// A harness with no mark here shows its first letter.
export function HarnessIcon({ harness }: { harness: string }) {
	const mark = marks[harness.toLowerCase()]
	return (
		<svg viewBox="0 0 24 24" width="1em" height="1em" fill="currentColor" aria-hidden="true">
			{mark ? (
				<path d={mark} />
			) : (
				<text x="12" y="19.5" textAnchor="middle" fontSize="21" fontWeight="650">
					{harness.charAt(0).toUpperCase()}
				</text>
			)}
		</svg>
	)
}
