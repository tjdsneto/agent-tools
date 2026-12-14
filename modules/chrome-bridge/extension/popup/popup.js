// A surface, not an implementation: the button calls the same registry entry the CLI
// reaches, via the service worker. Nothing here knows how to count a bookmark.

const BASE = 'http://127.0.0.1:8787'

const state = document.getElementById('state')
const detail = document.getElementById('detail')
const result = document.getElementById('result')
const countButton = document.getElementById('count')

function row(key, value) {
	const dt = document.createElement('dt')
	dt.textContent = key
	const dd = document.createElement('dd')
	// textContent, not innerHTML: extension_id and the daemon version end up here, and
	// building markup from daemon output is a habit worth not forming.
	dd.textContent = value
	detail.append(dt, dd)
}

async function refresh() {
	detail.replaceChildren()
	try {
		const info = await (await fetch(`${BASE}/health`)).json()
		const ago = info.last_poll_seconds_ago
		// "Is a poll parked right now" is false for a few ms between 25s cycles, so a
		// recent poll counts as talking. Gating on parked alone would make this flicker.
		const talking = info.extension_parked || (ago !== null && ago < 35)
		state.textContent = talking ? 'up · Chrome talking' : 'up · Chrome not polling'
		state.className = talking ? 'up' : 'down'
		row('queue', info.queue_depth)
		row('uptime', `${info.uptime_seconds}s`)
		row('last poll', ago === null ? 'never' : `${ago}s ago`)
		// Compare what the daemon saw declared on the poll against what THIS popup is
		// running. They differ when the extension was edited and reloaded but the worker
		// serving polls is older, or vice versa — a state worth seeing rather than guessing.
		const loaded = chrome.runtime.getManifest().version
		const polling = info.extension_version
		row('ext', polling && polling !== loaded ? `${loaded} (polling ${polling})` : loaded)
	} catch (err) {
		state.textContent = 'daemon down'
		state.className = 'down'
		row('fix', 'chrome-bridge start')
	}
}

countButton.addEventListener('click', async () => {
	result.textContent = '…'
	countButton.disabled = true
	try {
		const reply = await chrome.runtime.sendMessage({
			type: 'command',
			name: 'bookmarks.count',
		})
		result.textContent = reply.error
			? `error: ${reply.error}`
			: `${reply.result.count} bookmarks`
	} catch (err) {
		// sendMessage rejects if the service worker cannot be reached at all.
		result.textContent = `error: ${(err && err.message) || err}`
	} finally {
		countButton.disabled = false
	}
})

refresh()
