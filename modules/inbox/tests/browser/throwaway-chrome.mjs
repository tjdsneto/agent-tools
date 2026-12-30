// Shared throwaway headless Chrome for inbox browser/visual tests.
//
// Registers SIGINT/SIGTERM/SIGHUP and process `exit` hooks so Chrome cannot
// outlive this Node process. Without that, an aborted test leaves orphans
// reparented to PID 1 (bridge-*/tabs-* profiles under $TMPDIR).
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";

// The limits are long because the test machine often runs several agents at once. They cost nothing when
// all goes well: only what never comes takes this long to fail. BROWSER in ../limits.py is longer than the
// first two together.
const START_LIMIT_MS = 60000; // for Chrome to start
const WORK_LIMIT_MS = 150000; // for the driver to finish after that
export const WAIT_LIMIT_MS = 30000; // for one thing to show on the page

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Asks look() until done(answer), and gives the last answer: what the page had when it was ready, or when time was up. */
export async function until(look, done = Boolean) {
	const end = Date.now() + WAIT_LIMIT_MS;
	let seen = await look();
	while (!done(seen) && Date.now() < end) {
		await sleep(100);
		seen = await look();
	}
	return seen;
}

/**
 * @param {object} opts
 * @param {string} opts.prefix  mkdtemp prefix, e.g. "bridge-"
 * @param {string[]} [opts.extraArgs]  flags inserted before about:blank
 * @param {() => void} [opts.onTimeout]  runs just before cleanup when the driver takes too long
 */
export function spawnThrowawayChrome({ prefix, extraArgs = [], onTimeout } = {}) {
	if (!prefix) throw new Error("spawnThrowawayChrome: prefix is required");

	const profile = mkdtempSync(join(tmpdir(), prefix));
	const chrome = spawn(CHROME, [
		"--headless=new",
		"--disable-gpu",
		"--no-first-run",
		"--no-default-browser-check",
		`--user-data-dir=${profile}`,
		"--remote-debugging-port=0",
		"--window-size=1280,1400",
		...extraArgs,
		"about:blank",
	], { stdio: "ignore" });

	let cleaned = false;
	let killer = null;

	const cleanup = () => {
		if (cleaned) return;
		cleaned = true;
		if (killer) {
			clearTimeout(killer);
			killer = null;
		}
		try {
			chrome.kill("SIGKILL");
		} catch {
			/* already gone */
		}
		try {
			rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
		} catch {
			/* profile may already be removed on the happy path */
		}
	};

	/** Chrome's debugging port, once Chrome has started. Every driver waits here, and its time to work counts from here. */
	const debuggingPort = async () => {
		const file = join(profile, "DevToolsActivePort");
		const end = Date.now() + START_LIMIT_MS;
		while (Date.now() < end && chrome.exitCode === null) {
			const port = existsSync(file) && readFileSync(file, "utf8").split("\n")[0].trim();
			if (port) {
				killer = setTimeout(stop, WORK_LIMIT_MS);
				return port;
			}
			await sleep(100);
		}
		console.error("Chrome never opened its debugging port");
		cleanup();
		process.exit(2);
	};

	const stop = () => {
		try {
			onTimeout?.();
		} catch {
			/* ignore */
		}
		cleanup();
		process.exit(2);
	};

	const onSignal = () => {
		cleanup();
		process.exit(2);
	};
	for (const sig of ["SIGINT", "SIGTERM", "SIGHUP"]) {
		process.on(sig, onSignal);
	}
	// Sync only — enough to signal Chrome and drop the temp profile.
	process.on("exit", cleanup);

	const exited = new Promise((resolve) => chrome.on("exit", resolve));

	return { chrome, exited, cleanup, debuggingPort, CHROME };
}
