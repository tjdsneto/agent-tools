// Loads an entry page at a desktop width and measures whether the view tabs all fit.
//
//   node tabs-wide.mjs <entry-url> [<width>] [<screenshot-path>]
//
// Prints one JSON object: { split, strip: {left, right, scrollWidth, clientWidth},
// tabs: [{label, left, right}] }. `split` says whether the wide split layout was active.
// A tab that overflows the strip's right edge (or a strip whose scrollWidth exceeds its
// clientWidth) means the pills are clipped at this width. When a screenshot path is given,
// a PNG of the page is written there after the measurement.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const [url, widthArg, shotPath] = process.argv.slice(2);
const width = Number(widthArg || "1280");
const { chrome, profile, exited, cleanup } = spawnThrowawayChrome({ prefix: "tabs-wide-", timeoutMs: 60000 });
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
	const box = (sel) => {
		const el = document.querySelector(sel);
		if (!el) return null;
		const r = el.getBoundingClientRect();
		return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, height: r.height };
	};
	const split = document.body.classList.contains("split");
	const strip = document.querySelector("nav.tabs");
	const s = strip.getBoundingClientRect();
	const tabs = [...strip.querySelectorAll("a")].map((a) => {
		const r = a.getBoundingClientRect();
		return { label: a.innerText.trim(), left: r.left, right: r.right, top: r.top, bottom: r.bottom };
	});
	return {
		split,
		bar: box("header.bar"),
		lead: box(".bar-in > .lead"),
		select: box(".proj select"),
		tools: box(".bar-in > .tools"),
		strip: { left: s.left, right: s.right, top: s.top, bottom: s.bottom, scrollWidth: strip.scrollWidth, clientWidth: strip.clientWidth },
		tabs,
	};
})()`;

await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: false });
const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
await send("Page.navigate", { url });
await loaded;
await sleep(200);
console.log(JSON.stringify(await evaluate(MEASURE)));
if (shotPath) {
	const shot = await send("Page.captureScreenshot", { format: "png" });
	writeFileSync(shotPath, Buffer.from(shot.result.data, "base64"));
}

ws.close();
chrome.kill("SIGTERM");
await exited;
cleanup();
process.exit(0);
