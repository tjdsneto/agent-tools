// The spine: one map of name -> async handler.
//
// Every surface (CLI, keyboard shortcut, popup) is a *caller* of dispatch(), never its own
// implementation. Adding a feature means adding a file under features/ that calls
// register() — nothing in this file, transport.js or sw.js should need to change. If a new
// feature forces an edit here, the boundary is wrong.

export const COMMANDS = {}

export function register(name, handler) {
	if (COMMANDS[name]) {
		// Loud, because a silent overwrite would mean one of two features quietly stops
		// working with no failing test anywhere to catch it.
		throw new Error(`chrome-bridge: duplicate command ${name}`)
	}
	COMMANDS[name] = handler
}

export async function dispatch(name, args) {
	const handler = COMMANDS[name]
	if (!handler) {
		throw new Error(`unknown command ${name} (known: ${Object.keys(COMMANDS).join(', ')})`)
	}
	return handler(args || {})
}
