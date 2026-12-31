import type { EntryHeaderProps } from '../components/EntryHeader'
import type { FilterField } from '../components/Filters'
import type { Message } from '../components/Thread'
import type { ViewTab } from '../components/ViewTabs'
import { nightlyImport } from './madeUp'

// What one entry's page shows, invented like the rest.

export const header: EntryHeaderProps = {
	id: 'wx-q31',
	title: 'How should the nightly import handle rows it has already stored?',
	project: nightlyImport.project,
	asker: 'shipper on 0140',
	session: { ...nightlyImport.session, details: ['Nightly import fixes', 'Working on: Make the nightly import finish', 'Last seen 20 min ago'] },
	when: 'Dec 14',
	ago: '16 d ago',
	at: '2026-12-14T09:12:00-03:00',
}

export const summary = '<p>The nightly import stops when it meets a reading that is already in the database. It has stopped three nights in a row, so the charts end on Friday.</p>'

export const longSummary = `<p>The nightly import stops when it meets a reading that is already in the database. It has stopped <strong>three nights in a row</strong>, so the charts end on Friday.</p>
${'<p>Each station sends its readings twice when its connection drops: once on time, and once more after it is back. The import was written before the stations did that, so it takes the second copy for a mistake and gives up on the whole night, the good readings included. The two nights before this one were loaded by hand.</p>'.repeat(4)}
<ul><li>Friday: stopped at row 812 of 1,204</li><li>Saturday: stopped at row 3</li><li>Sunday: stopped at row 640</li></ul>`

// A chart, drawn, so no story needs a file from anywhere.
export function picture(width = 960, height = 420): string {
	const bars = [38, 61, 74, 52, 88, 12, 9, 7].map((tall, index) => {
		const step = width / 9
		return `<rect x="${step * (index + 0.6)}" y="${height * (1 - tall / 100) - 30}" width="${step * 0.7}" height="${(height * tall) / 100}" rx="4" fill="${index > 4 ? '#dc2626' : '#2563eb'}"/>`
	})
	return `data:image/svg+xml,${encodeURIComponent(
		`<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"><rect width="100%" height="100%" fill="#f8fafc"/>${bars.join('')}</svg>`,
	)}`
}

export const digest = `<p>The two ways to go on, on the same three nights:</p>
<table><thead><tr><th>Way</th><th>Readings kept</th><th>Time</th></tr></thead><tbody><tr><td>Skip what it has</td><td>3,612 of 3,612</td><td>4 min</td></tr><tr><td>Drop the old rows</td><td>3,612 of 3,612</td><td>2 min</td></tr></tbody></table>
<figure class="inline-media"><a href="${picture()}" target="_blank" rel="noopener" data-image="readings.png" data-image-size="48213" title="Open readings.png full size"><img src="${picture()}" alt="Readings stored for each night, with the last three nearly empty"></a><figcaption>Readings stored for each night, with the last three nearly empty</figcaption></figure>
<h2>What I would do</h2>
<ol><li>Skip the rows it already has.</li><li>Say how many in the log, with <code>--count-skipped</code>.</li></ol>
<pre><code>import --night 2026-12-14 --skip-stored</code></pre>
<p>The whole log: <a class="art-chip" href="#log" data-artifact="import.log" data-artifact-size="20480"><span>import.log</span> <small>20.0 KB</small></a></p>`

export const context = '<p>The <strong>nightly import</strong> copies every station’s readings into the database at 02:00. The charts are drawn from there.</p>'

export const detail = '<h2>How it was measured</h2><p>Both ways ran on a copy of the database, three times each. The times above are the middle ones.</p>'

export const messages: Message[] = [
	{ id: 1, from: 'me', text: 'Do the stations ever send a different value the second time?', when: 'Dec 14', at: '2026-12-14T10:02:00-03:00', delivered: true },
	{ id: 2, from: 'agent', html: '<p>No. I compared <strong>all 214 repeated readings</strong> of those nights: the values are the same.</p>', when: 'Dec 14', at: '2026-12-14T10:05:00-03:00' },
	{ id: 3, from: 'me', text: 'Thanks. Show it on the picture too.', when: '08:15', at: '2026-12-30T08:15:00-03:00', delivered: false },
]

const html = (body: string) => `data:text/html;charset=utf-8,${encodeURIComponent(body)}`

// The agent's page: it says how tall it is, as the Inbox has every one of them do.
export const agentPage = html(`<!doctype html><meta name="color-scheme" content="light dark"><style>body{margin:0;font:16px/1.5 system-ui,sans-serif}button{min-height:44px;margin:0 8px 8px 0;padding:0 16px;border:1px solid #868d99;border-radius:10px;background:transparent;color:inherit;font:inherit}</style>
<p>Two ways to draw a night with repeated readings:</p><button data-choice="skip">One bar, the second copy left out</button><button data-choice="drop">Two bars, one over the other</button>
<p>The third is <button data-image="readings.png">readings.png</button></p>
<script>const say=(inbox,value)=>parent.postMessage({inbox,value},'*');addEventListener('load',()=>say('height',document.documentElement.scrollHeight));addEventListener('message',(e)=>e.data.inbox==='measure'&&say('height',document.documentElement.scrollHeight));addEventListener('pointerdown',()=>say('used'));document.addEventListener('click',(e)=>{const c=e.target.closest('[data-choice]');if(c)say('choice',c.dataset.choice);const i=e.target.closest('[data-image]');if(i)say('image',i.dataset.image)})</script>`)

export const silentPage = html('<!doctype html><p>It never says how tall it is.</p>')

export const viewTabs: ViewTab[] = [
	{ label: 'To answer', href: '#to-answer', current: true, count: 7, of: 'questions' },
	{ label: 'Updates', href: '#updates', count: 12, of: 'unread' },
	{ label: 'Runs', href: '#runs' },
	{ label: 'Done', href: '#done' },
]

const field = (key: string, label: string, any: string | null, options: string[][]): FilterField => ({
	key,
	label,
	value: any === null ? options[0][0] : '',
	options: [...(any === null ? [] : [['', any]]), ...options].map(([value, label]) => ({ value, label })),
})

export const filterFields: FilterField[] = [
	field('kind', 'Type', 'Any type', [['ask', 'Question'], ['post', 'Report']]),
	field('engine', 'Engine', 'Any engine', [['claude', 'claude'], ['codex', 'codex'], ['cursor', 'cursor']]),
	field('state', 'State', 'Any state', [['open', 'open'], ['answered', 'answered'], ['read', 'read']]),
	field('sort', 'Sort by', null, [['needs', 'Needs you first'], ['newest', 'Newest'], ['oldest', 'Oldest']]),
]
