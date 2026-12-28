// Drives one entry page on phone (390px) and desktop (1280px) in throwaway headless Chrome
// for test_improve_browser.py.
//
//   node improve.mjs <entry-url>
//
// Checks the Improve split button beside Dismiss, opens "Improve with feedback…", opens the
// dialog, checks viewport bounds, submits feedback, and verifies "Improving… (round 1)".
// When CAPTURE_DIR is set, saves PNG screenshots there for visual review.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const url = process.argv[2];
const captureDir = process.env.CAPTURE_DIR || "";
if (captureDir) mkdirSync(captureDir, { recursive: true });

const { profile, cleanup } = spawnThrowawayChrome({ prefix: "improve-", timeoutMs: 45000 });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

let port;
for (let i = 0; i < 150 && !port; i++) {
	const file = join(profile, "DevToolsActivePort");
	if (existsSync(file)) port = readFileSync(file, "utf8").split("\n")[0].trim();
	else await sleep(100);
}
if (!port) {
	cleanup();
	console.error("Chrome never opened its debugging port");
	process.exit(2);
}
const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((resolve) => ws.addEventListener("open", resolve));
let nextId = 0;
const pending = new Map();
const waiters = [];
ws.addEventListener("message", (ev) => {
	const msg = JSON.parse(ev.data);
	if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
	else if (msg.method) waiters.filter((x) => x.method === msg.method).forEach((x) => x.resolve(msg));
});
const send = (method, params = {}) => new Promise((resolve) => {
	const id = ++nextId;
	pending.set(id, resolve);
	ws.send(JSON.stringify({ id, method, params }));
});
const evaluate = async (expression) =>
	(await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result.result.value;

const shot = async (name) => {
	if (!captureDir) return;
	const { result } = await send("Page.captureScreenshot", { format: "png" });
	writeFileSync(join(captureDir, name), Buffer.from(result.data, "base64"));
};

await send("Page.enable");

async function checkViewport(name, width, height, mobile) {
	await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile });
	const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
	await send("Page.navigate", { url });
	await loaded;
	await sleep(300);

	const base = await evaluate(`(() => {
		const main = document.querySelector('.improve-main');
		const toggle = document.querySelector('.improve-toggle');
		// Dismiss: the wide button under an unreachable notice, otherwise the bar's "…" menu that holds it.
		const drop = document.querySelector('.dismiss-actions .dismiss .btn, .bar .more-menu summary');
		const sub = document.querySelector('.meta.sub');
		const bar = document.querySelector('.bar');
		const mr = main?.getBoundingClientRect();
		const tr = toggle?.getBoundingClientRect();
		const dr = drop?.getBoundingClientRect();
		return {
			w: innerWidth, sw: document.documentElement.scrollWidth,
			main: mr ? { l: Math.round(mr.left), r: Math.round(mr.right), t: Math.round(mr.top), h: Math.round(mr.height) } : null,
			toggle: tr ? { l: Math.round(tr.left), r: Math.round(tr.right), t: Math.round(tr.top), h: Math.round(tr.height) } : null,
			drop: dr ? { l: Math.round(dr.left), r: Math.round(dr.right), t: Math.round(dr.top), h: Math.round(dr.height) } : null,
			wide: !!document.querySelector('.dismiss-actions .improve-split'),
			inChipLine: !!(sub && sub.querySelector('.improve-split')),
			barBottom: bar ? Math.round(bar.getBoundingClientRect().bottom) : null,
		};
	})()`);
	await shot(`${name}-rest.png`);

	await evaluate("document.querySelector('[data-improve-menu]').click()");
	await sleep(100);
	const menu = await evaluate(`(() => {
		const m = document.querySelector('.improve-menu');
		const r = m?.getBoundingClientRect();
		return {
			visible: Boolean(m && !m.hidden),
			l: r ? Math.round(r.left) : -1,
			r: r ? Math.round(r.right) : 9999,
			w: innerWidth,
		};
	})()`);
	await shot(`${name}-menu.png`);

	await evaluate("document.querySelector('[data-open-improve]').click()");
	await sleep(150);
	const dialog = await evaluate(`(() => {
		const d = document.querySelector('dialog.improve-dialog');
		const rev = document.querySelector('dialog.review:not(.improve-dialog)');
		const ta = d?.querySelector('textarea[name="feedback"]');
		const dr = d?.getBoundingClientRect();
		return {
			open: Boolean(d && d.open),
			reviewOpen: Boolean(rev && rev.open),
			hasTextarea: Boolean(ta),
			l: dr ? Math.round(dr.left) : -1,
			r: dr ? Math.round(dr.right) : 9999,
			w: innerWidth,
		};
	})()`);
	await shot(`${name}-dialog.png`);

	await evaluate("document.querySelector('[data-close-improve]').click()");
	await sleep(100);
	return { base, menu, dialog };
}

const desktop = await checkViewport("desktop", 1280, 900, false);
const phone = await checkViewport("phone", 390, 844, true);

// Submit feedback on phone width and confirm reload shows "Improving… (round 1)".
await evaluate("document.querySelector('[data-improve-menu]').click()");
await sleep(50);
await evaluate("document.querySelector('[data-open-improve]').click()");
await sleep(100);
await evaluate(`(() => {
	const ta = document.querySelector('dialog.improve-dialog textarea[name="feedback"]');
	ta.value = 'Explain what a lease is in plain words';
	ta.dispatchEvent(new Event('input', { bubbles: true }));
})()`);
const submittedLoad = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
await evaluate("document.querySelector('dialog.improve-dialog button[type=\"submit\"]').click()");
await submittedLoad;
await sleep(300);

const runningPhone = await evaluate(`(() => {
	const st = document.querySelector('.improve-status');
	const main = document.querySelector('.improve-main');
	const toggle = document.querySelector('.improve-toggle');
	return {
		statusText: st ? st.textContent.trim() : '',
		mainDisabled: Boolean(main && main.disabled),
		toggleDisabled: Boolean(toggle && toggle.disabled),
		againDisabled: Boolean(document.querySelector('[data-open-improve]')?.disabled),
		feedbackDisabled: Boolean(document.querySelector('[data-open-review]')?.disabled),
		w: innerWidth, sw: document.documentElement.scrollWidth,
	};
})()`);
await shot("phone-running.png");

await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false });
await sleep(200);
await shot("desktop-running.png");

if (captureDir) {
	await send("Emulation.setMediaFeaturesOverride", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
	await sleep(200);
	await shot("desktop-dark.png");
	await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
	await sleep(200);
	await shot("phone-dark.png");
}

console.log(JSON.stringify({ desktop, phone, runningPhone }));
ws.close();
cleanup();
