// Meta commands about the bridge itself, not about any browser data.

import { register, COMMANDS } from '../registry.js'

register('bridge.commands', async () => {
	// What is ACTUALLY loaded right now, which is not the same as what is on disk — MV3
	// service workers do not hot-reload. Use this after reloading the extension to confirm
	// a new command landed, instead of probing it and reading an "unknown command" error.
	return { commands: Object.keys(COMMANDS).sort() }
})

// DELIBERATELY NOT IMPLEMENTED: a `bridge.reload` calling chrome.runtime.reload().
//
// Measured 2026-08-11 in the integration harness: the reload fires (the service worker
// target disappears) but the reloaded extension leaves the worker DORMANT indefinitely —
// observed 33s with no worker and no recovery. chrome.alarms are cleared by an extension
// reload, so the 30s keepalive that would normally revive it is gone too, and nothing
// wakes the worker until an external event arrives.
//
// The result is a command that silently disables the bridge, which is strictly worse than
// asking a human to click reload once. If you want to remove that click, the only route
// that actually works is launching Chrome with --remote-debugging-port and driving
// Extensions.loadUnpacked + a wake page over CDP, exactly as the integration test does —
// but an open debug port lets any local process drive the whole browser, which is a far
// bigger exposure than this bridge. Do not add it without deciding that trade explicitly.
