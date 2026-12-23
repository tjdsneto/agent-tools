// Drives one entry page with an html page and media attachments in throwaway headless Chrome,
// for test_gallery_browser.py. The frame's own document is blocked, as a browser that refuses a
// sandboxed frame does, while its files stay reachable.
//
//   node gallery.mjs <entry-url> <blocked-frame-url-pattern>
//
// Prints one JSON line: the gallery's pictures and clips at 1280 and 390 px wide.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const [url, blocked] = process.argv.slice(2);
const { chrome, profile, cleanup } = spawnThrowawayChrome({ prefix: "gallery-", timeoutMs: 50000 });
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
const errors = [];
const blockedSeen = [];
ws.addEventListener("message", (ev) => {
	const msg = JSON.parse(ev.data);
	if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
	else if (msg.method) {
		if (msg.method === "Runtime.exceptionThrown") errors.push(msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text);
		// The pane answers a request from a sandboxed frame with ERR_BLOCKED_BY_CLIENT; so does this.
		if (msg.method === "Fetch.requestPaused") {
			blockedSeen.push(msg.params.request.url);
			send("Fetch.failRequest", { requestId: msg.params.requestId, errorReason: "BlockedByClient" });
		}
		waiters.filter((x) => x.method === msg.method).forEach((x) => x.resolve(msg));
	}
});
const send = (method, params = {}) => new Promise((resolve) => {
	const id = ++nextId;
	pending.set(id, resolve);
	ws.send(JSON.stringify({ id, method, params }));
});
const evaluate = async (expression) =>
	(await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result.result.value;
const viewport = (width) => send("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: width < 600 });

// What the gallery shows, once every picture has loaded and every clip has a frame to draw (or 8 s passed).
const look = () => evaluate(`(async () => {
	const g = document.querySelector("section.gallery");
	if (!g) return null;
	const imgs = [...g.querySelectorAll("img")], vids = [...g.querySelectorAll("video")];
	for (let i = 0; i < 80; i++) {
		if (imgs.every((im) => im.complete && im.naturalWidth > 0) && vids.every((v) => v.readyState >= 2)) break;
		await new Promise((r) => setTimeout(r, 100));
	}
	const box = (el) => { const r = el.getBoundingClientRect(); return { left: Math.round(r.left), right: Math.round(r.right), width: Math.round(r.width) }; };
	const cards = [...g.querySelectorAll("figure.gal")];
	return {
		names: cards.map((f) => f.querySelector("figcaption b").textContent),
		imgs: imgs.map((im) => ({ name: im.alt, natural: im.naturalWidth, shown: Math.round(im.getBoundingClientRect().width) })),
		vids: vids.map((v) => ({ readyState: v.readyState, error: v.error && v.error.code, width: Math.round(v.getBoundingClientRect().width) })),
		cards: cards.map(box),
		tops: [...new Set(cards.map((f) => Math.round(f.getBoundingClientRect().top)))].length,
		viewport: innerWidth,
	};
})()`);

await send("Page.enable");
await send("Runtime.enable");
await send("Fetch.enable", { patterns: [{ urlPattern: blocked }] });
await viewport(1280);
const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
await send("Page.navigate", { url });
await loaded;
const wide = await look();
await viewport(390);
await sleep(300);
const narrow = await look();
const frameHeight = await evaluate("Math.round(document.querySelector('.frame iframe').getBoundingClientRect().height)");

console.log(JSON.stringify({ wide, narrow, frameHeight, blocked: blockedSeen, pageErrors: errors }));
ws.close();
chrome.kill("SIGTERM");
await sleep(300);
cleanup();
process.exit(0);
