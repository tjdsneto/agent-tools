// Loads the feed at phone and desktop widths and measures each row's anatomy:
// about line, two-line title, suggested line, exception chips and avatar initials.
//
//   node rows.mjs <feed-url> [<width> ...]
//
// Prints one JSON line keyed by width: { vw, docW, rows: [...] }.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const [url, ...rest] = process.argv.slice(2);
const widths = (rest.length ? rest : ["390", "1280"]).map(Number);
const { chrome, profile, exited, cleanup } = spawnThrowawayChrome({ prefix: "rows-", timeoutMs: 80000 });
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
	const rect = (el) => {
		if (!el) return null;
		const r = el.getBoundingClientRect();
		return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
	};
	const rows = [...document.querySelectorAll("a.row")].map((a) => {
		const title = a.querySelector("b");
		const cs = getComputedStyle(title);
		const av = a.querySelector(".av");
		const sg = a.querySelector(".sg");
		const ctx = a.querySelector(".ctx");
		const chips = a.querySelector(".chips");
		const r = rect(a);
		const t = rect(title);
		return {
			title: title.textContent,
			titleHeight: t.height,
			lineHeight: parseFloat(cs.lineHeight),
			avatar: av ? av.textContent.trim() : null,
			suggested: sg ? sg.textContent.trim() : null,
			suggestedRect: rect(sg),
			about: ctx ? ctx.textContent.trim() : null,
			aboutRect: rect(ctx),
			chips: chips ? chips.textContent.trim() : null,
			row: r,
		};
	});
	return { vw: innerWidth, docW: document.documentElement.scrollWidth, rows };
})()`;

await send("Page.enable");
const results = {};
for (const width of widths) {
	const height = width < 760 ? 844 : 800;
	await send("Emulation.setDeviceMetricsOverride", {
		width, height, deviceScaleFactor: width < 760 ? 2 : 1, mobile: width < 760,
	});
	await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });
	const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
	await send("Page.navigate", { url });
	await loaded;
	await sleep(200);
	results[width] = await evaluate(MEASURE);
}
console.log(JSON.stringify(results));

ws.close();
chrome.kill("SIGTERM");
await exited;
cleanup();
process.exit(0);
