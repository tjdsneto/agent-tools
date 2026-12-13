// Wiring only. Features register themselves on import; the surfaces below are thin
// adapters onto the same registry, so a feature is implemented once and reachable from
// all of them.

import { dispatch } from './registry.js'
import { startPolling, health } from './transport.js'
import './features/bookmarks.js'
import './features/bridge.js'

// Keepalive. Measured on Chrome 151: a 30s alarm keeps the worker alive indefinitely,
// because the alarm event being *dispatched* resets the 30s idle timer even when its
// handler sends nothing at all. Alarms also persist across worker death, so this is what
// revives a worker that was killed while Chrome sat idle. Do not remove it in favour of
// the parked poll — a hanging fetch was measured NOT to keep the worker alive.
chrome.alarms.create('keepalive', { periodInMinutes: 0.5 })
chrome.alarms.onAlarm.addListener(() => startPolling())

// Surface: keyboard shortcut. Notifications are the only feedback channel a shortcut has.
chrome.commands.onCommand.addListener(async command => {
	if (command !== 'bridge-health') return
	let message
	try {
		const info = await health()
		const ago = info.last_poll_seconds_ago
		message =
			`bridge up · queue ${info.queue_depth} · ` +
			`up ${info.uptime_seconds}s · last poll ${ago === null ? 'never' : `${ago}s ago`}`
	} catch (err) {
		message = 'bridge DOWN — daemon not reachable (chrome-bridge start)'
	}
	chrome.notifications.create({
		type: 'basic',
		iconUrl: 'icon.png',
		title: 'chrome-bridge',
		message,
	})
})

// Surface: the popup (and anything else in-extension) calls commands by name.
chrome.runtime.onMessage.addListener((msg, _sender, respond) => {
	// Any message also revives polling, which is what makes the popup a reliable way to
	// wake a dead worker by hand.
	startPolling()
	if (msg && msg.type === 'command') {
		dispatch(msg.name, msg.args)
			.then(result => respond({ result }))
			.catch(err => respond({ error: String((err && err.message) || err) }))
		return true // keep the channel open for the async respond
	}
	respond({ ok: true })
	return true
})

startPolling()
