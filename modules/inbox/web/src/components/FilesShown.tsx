import { DocumentIcon, OpenIcon } from '../icons'
import type { FileLink } from './Markdown'
import { sizeInWords } from './size'
import styles from './FilesShown.module.css'

export type ShownFile = FileLink & {
	kind: 'image' | 'video' | 'audio' | 'text' | 'embed'
	// Where a hosted player lives: "YouTube".
	provider?: string
}

export type FilesShownProps = {
	files: ShownFile[]
	onImage: (image: FileLink) => void
	onText: (file: FileLink) => void
}

function Media({ file, onImage }: { file: ShownFile; onImage: FilesShownProps['onImage'] }) {
	const { name, url, kind } = file
	if (kind === 'video') return <video src={url} controls playsInline preload="metadata" aria-label={name} />
	if (kind === 'audio') return <audio src={url} controls preload="metadata" aria-label={name} />
	return (
		<a
			href={url}
			target="_blank"
			rel="noopener"
			title={`Open ${name} full size`}
			onClick={(event) => {
				// With a key held the browser opens it its own way.
				if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
				event.preventDefault()
				onImage(file)
			}}
		>
			<img src={url} alt={name} />
		</a>
	)
}

// The files the entry came with and no text of it places: what can be seen or heard is, and the rest is
// a button that opens it.
export function FilesShown({ files, onImage, onText }: FilesShownProps) {
	const media = files.filter(({ kind }) => kind === 'image' || kind === 'video' || kind === 'audio')
	const links = files.filter((file) => !media.includes(file))
	return (
		<div className={styles.files}>
			{media.map((file) => (
				<figure key={file.name}>
					<Media file={file} onImage={onImage} />
					<figcaption>{file.name}</figcaption>
				</figure>
			))}
			{links.length > 0 && (
				<ul>
					{links.map((file) => (
						<li key={file.name}>
							{file.kind === 'text' ? (
								<button type="button" onClick={() => onText(file)}>
									<DocumentIcon />
									<span>{file.name}</span>
									{file.size !== undefined && <small>{sizeInWords(file.size)}</small>}
								</button>
							) : (
								<a href={file.url} target="_blank" rel="noopener">
									<OpenIcon />
									<span>
										Open {file.name} on {file.provider ?? 'its site'}
									</span>
								</a>
							)}
						</li>
					))}
				</ul>
			)}
		</div>
	)
}
