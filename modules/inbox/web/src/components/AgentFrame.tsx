import { useEffect, useEffectEvent, useRef, useState } from 'react'
import type { FileLink } from './Markdown'
import styles from './AgentFrame.module.css'

export type AgentFrameProps = {
	// Its address and the sandbox it runs in, both as the Inbox gave them.
	src: string
	sandbox: string
	// The options a press in it may pick, and the pictures it may ask to open.
	choices?: string[] | null
	images: Record<string, { url: string; size?: number }>
	// What it shows, to open one by one when it does not load.
	files: FileLink[]
	// How the answer below relates to it, while there is one to give.
	note?: string
	onChoice?: (id: string) => void
	onImage: (image: FileLink) => void
	onText: (name: string) => void
	// He did something in it, so it must not be drawn again under him.
	onUse?: () => void
}

type Message = { inbox?: string; value?: unknown }

// The page an agent built for the question. It runs on another origin and can only send messages, and
// each one is checked here: it never gives an address, and it never answers.
export function AgentFrame({ src, sandbox, choices, images, files, note, onChoice, onImage, onText, onUse }: AgentFrameProps) {
	const frame = useRef<HTMLIFrameElement>(null)
	const [height, setHeight] = useState<number>()
	const [silent, setSilent] = useState(false)
	const [shownSrc, setShownSrc] = useState(src)
	const askedForTop = useRef(-Infinity)

	// A newer version of it is a new address.
	if (shownSrc !== src) {
		setShownSrc(src)
		setHeight(undefined)
		setSilent(false)
	}

	const toTop = () => frame.current?.scrollIntoView({ block: 'start' })

	const heard = useEffectEvent((event: MessageEvent<Message | null>) => {
		if (!frame.current || event.source !== frame.current.contentWindow || !event.data) return
		const { inbox, value } = event.data
		switch (inbox) {
			case 'height': {
				const tall = Math.ceil(Number(value))
				if (!Number.isFinite(tall) || tall <= 0) return
				setHeight(tall)
				setSilent(false)
				// The height of a screen it has just gone to comes right after the message that says so.
				if (performance.now() - askedForTop.current < 300) {
					frame.current.style.height = `${tall}px`
					toTop()
				}
				return
			}
			// It shows a new screen: open it at its top. The page inside cannot do it in Safari on a phone.
			case 'top':
				askedForTop.current = performance.now()
				toTop()
				return
			case 'used':
				onUse?.()
				return
			case 'image':
				if (typeof value === 'string' && Object.hasOwn(images, value)) onImage({ name: value, ...images[value] })
				return
			case 'artifact':
				if (typeof value === 'string') onText(value)
				return
			case 'choice':
				if (choices?.includes(String(value))) onChoice?.(String(value))
		}
	})

	useEffect(() => {
		const listen = (event: MessageEvent) => heard(event)
		window.addEventListener('message', listen)
		return () => window.removeEventListener('message', listen)
	}, [])

	const used = useEffectEvent(() => onUse?.())

	// A press inside a hosted player reaches no page, but it takes the focus from this one.
	useEffect(() => {
		const left = () => document.activeElement === frame.current && used()
		window.addEventListener('blur', left)
		return () => window.removeEventListener('blur', left)
	}, [])

	// A frame that never says how tall it is did not load.
	const known = height !== undefined
	useEffect(() => {
		if (known) return
		const ask = setTimeout(() => frame.current?.contentWindow?.postMessage({ inbox: 'measure' }, '*'), 2500)
		const giveUp = setTimeout(() => setSilent(true), 5000)
		return () => {
			clearTimeout(ask)
			clearTimeout(giveUp)
		}
	}, [src, known])

	return (
		<div className={styles.frame}>
			<p className={styles.silent} role="status">
				{silent && (
					<>
						The picture did not load.{' '}
						<a href={src} target="_blank" rel="noopener">
							Open it in a new tab
						</a>
						.
						{files.length > 0 && ' Its files: '}
						{files.map(({ name, url }, index) => (
							<span key={name}>
								{index > 0 && ', '}
								<a href={url} target="_blank" rel="noopener">
									{name}
								</a>
								{index === files.length - 1 && '.'}
							</span>
						))}
					</>
				)}
			</p>
			<iframe ref={frame} src={src} sandbox={sandbox} title="Agent attachment" scrolling="no" style={{ height: height ?? 0 }} />
			{note && <p className={styles.note}>{note}</p>}
		</div>
	)
}
