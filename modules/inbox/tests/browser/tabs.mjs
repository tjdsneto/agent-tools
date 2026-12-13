// Loads the feed at phone widths and measures the view tabs.
//
//   node tabs.mjs <feed-url> <width> [<width> ...]
//
// Prints one JSON line keyed by width: { strip: {left, right, fadeStart, scrollWidth, clientWidth},
// tabs: [{label, top, bottom, left, right, hitAbove, hitBelow}] }.
// hitAbove and hitBelow say whether a tap 3px outside the pill's top and bottom edge
// still lands on that tab's link, which together make the 36px pill a 42px+ target.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const [url, ...rest] = process.argv.slice(2);
const widths = (rest.length ? rest : ["375"]).map(Number);
const { chrome, profile, exited, cleanup } = spawnThrowawayChrome({ prefix: "tabs-", timeoutMs: 60000 });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

let port;
for (let i = 0; i < 300 && !port; i++) {
	const file = join(profile, "DevToolsActivePort");
	if (existsSync(file)) port = readFileSync(file, "utf8").split("\n")[0].trim();
	else await sleep(100);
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

const MEASURE = `(() => {
	const strip = document.querySelector("nav.tabs");
	const s = strip.getBoundingClientRect();
	const fade = parseFloat(getComputedStyle(strip).maskImage.match(/(\\d+(?:\\.\\d+)?)px/)?.[1] || "0");
	const hit = (a, x, y) => document.elementFromPoint(x, y)?.closest("a") === a;
	const tabs = [...strip.querySelectorAll("a")].map((a) => {
		const r = a.getBoundingClientRect();
		const x = (r.left + r.right) / 2;
		return {
			label: a.innerText.trim(), top: r.top, bottom: r.bottom, left: r.left, right: r.right,
			hitAbove: hit(a, x, r.top - 3), hitBelow: hit(a, x, r.bottom + 3),
		};
	});
	return {
		strip: { left: s.left, right: s.right, fadeStart: s.right - fade, scrollWidth: strip.scrollWidth, clientWidth: strip.clientWidth },
		tabs,
	};
})()`;

await send("Page.enable");
const results = {};
const shots = process.env.ACTIVITY_SHOTS;
for (const width of widths) {
	const mobile = width < 760;
	await send("Emulation.setDeviceMetricsOverride", {
		width, height: mobile ? 844 : 900, deviceScaleFactor: 1, mobile,
	});
	const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
	await send("Page.navigate", { url });
	await loaded;
	await sleep(200);
	results[width] = await evaluate(MEASURE);
	results[width].activity = await evaluate(`(() => {
		const summary = document.querySelector(".activity-group summary");
		if (!summary) return null;
		summary.click();
		// Deliver the same message as a store update after the initial handshake.
		if (!open) es.dispatchEvent(new MessageEvent("message"));
		es.dispatchEvent(new MessageEvent("message"));
		return {
			expanded: summary.parentElement.open,
			reloadOffered: !document.getElementById("stale").hidden,
		};
	})()`);
	if (shots) {
		const shot = await send("Page.captureScreenshot", { format: "png" });
		writeFileSync(join(shots, `activity-${width}.png`), Buffer.from(shot.result.data, "base64"));
	}
}
console.log(JSON.stringify(results));

ws.close();
chrome.kill("SIGTERM");
await exited;
cleanup();
process.exit(0);
