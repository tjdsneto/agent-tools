// Long-poll transport.
//
// The worker parks a GET /poll; the daemon answers it the moment a command is queued.
// Replies and change events go back as POSTs.
//
// TWO MEASURED FACTS THIS DEPENDS ON (Chrome 151) — see
// docs/superpowers/specs/2026-08-07-chrome-extension-spike-findings.md:
//
// 1. An idle connection does NOT keep an MV3 worker alive: it is killed at exactly 30.0s
//    of no dispatched events, and outstanding I/O does not count. The park is 25s server
//    side, and sw.js registers a 30s alarm, which is what actually holds the worker up.
//
// 2. `Origin` and `host_permissions` are mutually exclusive. Host permissions make Chrome
//    bypass CORS, and a non-CORS request carries no Origin — which is the header the
//    daemon authenticates us by. THIS IS WHY manifest.json HAS NO host_permissions.
//    Adding `http://127.0.0.1/*` there would silently break auth: every request would
//    start arriving with no Origin and the daemon would 403 all of them.

import { dispatch } from './registry.js'

// Fixed port. The daemon records its actual port in data/port, but an extension cannot
// read files, so this is the one piece of shared configuration that has to be duplicated.
const BASE = 'http://127.0.0.1:8787'

const RETRY_MS = 2000
// A 401/403 is a configuration error (usually a stale data/extension-id after the repo
// moved) and will not fix itself in two seconds. Backing off hard matters: fetch resolves
// normally for a 403, so without this the poll loop would spin as fast as the daemon can
// answer, burning CPU and filling the log.
const REFUSED_MS = 30000

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))

export async function postEvent(record) {
	try {
		await fetch(`${BASE}/event`, {
			method: 'POST',
			headers: { 'content-type': 'application/json' },
			body: JSON.stringify(record),
		})
	} catch (err) {
		// The daemon being down must never break browsing. The event is lost — accepted,
		// because queueing inside the browser would mean persisting state the worker is
		// killed too often to hold reliably.
		console.warn('chrome-bridge: event dropped, daemon unreachable', err)
	}
}

async function reply(id, payload) {
	await fetch(`${BASE}/reply`, {
		method: 'POST',
		headers: { 'content-type': 'application/json' },
		body: JSON.stringify({ id, ...payload }),
	})
}

async function runCommand(cmd) {
	try {
		await reply(cmd.id, { result: await dispatch(cmd.name, cmd.args) })
	} catch (err) {
		await reply(cmd.id, { error: String((err && err.message) || err) })
	}
}

let running = false

export function startPolling() {
	// Module scope, so a revived worker (which re-runs this file from scratch) starts a
	// fresh loop while a still-live one is never doubled up.
	if (running) return
	running = true
	;(async () => {
		// Declared on every poll rather than via a command: it costs nothing, needs no
		// round trip, and means /health always knows which version is actually RUNNING.
		// Comparing that against manifest.json on disk is the only reliable way to detect
		// that the extension needs reloading, since MV3 workers do not hot-reload.
		const version = chrome.runtime.getManifest().version
		for (;;) {
			try {
				const res = await fetch(`${BASE}/poll?v=${encodeURIComponent(version)}`)
				if (res.status === 200) {
					const { commands } = await res.json()
					// Commands run concurrently: one slow handler must not delay the
					// others, and each replies independently.
					await Promise.all(commands.map(runCommand))
				} else if (res.status === 401 || res.status === 403) {
					console.error(
						`chrome-bridge: daemon refused this extension (${res.status}). ` +
							'Check chrome-bridge/data/extension-id matches this extension id.'
					)
					await sleep(REFUSED_MS)
				}
				// 204 is the normal idle case: park expired with nothing queued. Loop
				// straight back into a new poll.
			} catch (err) {
				// Daemon down or restarting. Keep trying; the alarm keeps us alive.
				await sleep(RETRY_MS)
			}
		}
	})()
}

export async function health() {
	const res = await fetch(`${BASE}/health`)
	return res.json()
}
