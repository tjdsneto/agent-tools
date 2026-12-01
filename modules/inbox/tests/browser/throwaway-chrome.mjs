// Shared throwaway headless Chrome for inbox browser/visual tests.
//
// Registers SIGINT/SIGTERM/SIGHUP and process `exit` hooks so Chrome cannot
// outlive this Node process. Without that, an aborted test leaves orphans
// reparented to PID 1 (bridge-*/tabs-* profiles under $TMPDIR).
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";

/**
 * @param {object} opts
 * @param {string} opts.prefix  mkdtemp prefix, e.g. "bridge-"
 * @param {string[]} [opts.extraArgs]  flags inserted before about:blank
 * @param {number} [opts.timeoutMs]  hard-kill + exit(2) after this many ms
 * @param {() => void} [opts.onTimeout]  runs just before cleanup on timeout
 */
export function spawnThrowawayChrome({ prefix, extraArgs = [], timeoutMs, onTimeout } = {}) {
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

	if (timeoutMs) {
		killer = setTimeout(() => {
			try {
				onTimeout?.();
			} catch {
				/* ignore */
			}
			cleanup();
			process.exit(2);
		}, timeoutMs);
	}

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

	return { chrome, profile, exited, cleanup, CHROME };
}
