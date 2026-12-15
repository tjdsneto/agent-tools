// Drives one entry page at phone width (390px) in throwaway headless Chrome for test_viewer_browser.py.
//
//   node viewer.mjs <entry-url>
//
// Verifies clicking an attached text artifact opens the in-entry viewer without navigation,
// renders text as text, fits phone width with >= 44px Close button, and closes back to the same entry.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const url = process.argv[2];
const { chrome, profile, cleanup } = spawnThrowawayChrome({ prefix: "viewer-", timeoutMs: 40000 });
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

await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
await send("Page.navigate", { url });
await loaded;
await sleep(500);

await evaluate(
	"(() => { window.__samePage = true; const c = document.querySelector('input[name=comment]');"
	+ " if (c) { c.value = 'draft comment'; c.dispatchEvent(new Event('input', {bubbles: true})); } })()",
);
const hrefBefore = await evaluate("location.href");
const initialWidth = await evaluate("({w: innerWidth, sw: document.documentElement.scrollWidth})");

await evaluate("document.querySelector('a[data-artifact=\"notes.md\"]').click()");
let opened = {};
for (let i = 0; i < 40; i++) {
	await sleep(100);
	opened = await evaluate(
		"(() => {"
		+ " const d = document.querySelector('dialog.viewer');"
		+ " const t = d ? d.querySelector('.viewer-text').textContent : '';"
		+ " const n = d ? d.querySelector('.viewer-name').textContent : '';"
		+ " const closeBtn = d ? d.querySelector('[data-close-viewer]') : null;"
		+ " const dr = d ? d.getBoundingClientRect() : null;"
		+ " const cr = closeBtn ? closeBtn.getBoundingClientRect() : null;"
		+ " return {"
		+ "  open: Boolean(d && d.open), name: n, text: t,"
		+ "  xss: typeof window.__xss,"
		+ "  w: innerWidth, sw: document.documentElement.scrollWidth,"
		+ "  dialogLeft: dr ? Math.round(dr.left) : -1, dialogRight: dr ? Math.round(dr.right) : 9999,"
		+ "  closeHeight: cr ? Math.round(cr.height) : 0,"
		+ "  href: location.href, samePage: window.__samePage === true"
		+ " };"
		+ "})()",
	);
	if (opened.open && opened.text && opened.text !== "Loading…") break;
}

await evaluate("document.querySelector('[data-close-viewer]').click()");
await sleep(150);
const closed = await evaluate(
	"(() => {"
	+ " const d = document.querySelector('dialog.viewer');"
	+ " const c = document.querySelector('input[name=comment]');"
	+ " return {"
	+ "  open: Boolean(d && d.open),"
	+ "  href: location.href, samePage: window.__samePage === true,"
	+ "  comment: c ? c.value : null"
	+ " };"
	+ "})()",
);

// Also click a text artifact button inside the sandboxed frame when present.
let fromFrame = null;
const hasFrame = await evaluate("Boolean(document.querySelector('.frame iframe'))");
if (hasFrame) {
	// Clear prior viewer content so fromFrame proves a fresh open after the frame click.
	await evaluate(
		"(() => { const d = document.querySelector('dialog.viewer');"
		+ " if (d) { d.querySelector('.viewer-name').textContent = ''; d.querySelector('.viewer-text').textContent = ''; } })()",
	);
	// On a phone an open question's picture sits in a closed Background; open it as a person would.
	await evaluate("(() => { const bg = document.querySelector('details.bg'); if (bg && !bg.open) bg.querySelector('summary').click(); })()");
	let frameReady = false;
	for (let i = 0; i < 50 && !frameReady; i++) {
		frameReady = await evaluate(
			"(() => { const f = document.querySelector('.frame iframe');"
			+ " if (!f) return false; const r = f.getBoundingClientRect(); return r.width > 0 && r.height > 0; })()",
		);
		if (!frameReady) await sleep(100);
	}
	await evaluate("document.querySelector('.frame iframe').scrollIntoView({block: 'center'})");
	await evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))");
	await sleep(150);
	const spot = await evaluate(
		"(() => { const r = document.querySelector('.frame iframe').getBoundingClientRect();"
		+ " return {x: r.left + 24, y: r.top + 24}; })()",
	);
	await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: spot.x, y: spot.y });
	await send("Input.dispatchMouseEvent", { type: "mousePressed", x: spot.x, y: spot.y, button: "left", clickCount: 1 });
	await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: spot.x, y: spot.y, button: "left", clickCount: 1 });
	for (let i = 0; i < 40; i++) {
		await sleep(100);
		fromFrame = await evaluate(
			"(() => { const d = document.querySelector('dialog.viewer');"
			+ " return { open: Boolean(d && d.open), name: d ? d.querySelector('.viewer-name').textContent : '',"
			+ "  text: d ? d.querySelector('.viewer-text').textContent : '', samePage: window.__samePage === true }; })()",
		);
		if (fromFrame.open && fromFrame.text && fromFrame.text !== "Loading…") break;
	}
	await evaluate("document.querySelector('[data-close-viewer]').click()");
}

console.log(JSON.stringify({ hrefBefore, initialWidth, opened, closed, fromFrame }));

ws.close();
chrome.kill("SIGTERM");
await sleep(300);
cleanup();
process.exit(0);
