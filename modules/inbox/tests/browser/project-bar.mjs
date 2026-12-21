// Loads inbox pages at the given widths and measures the bar's project picker.
//
//   node project-bar.mjs <base-url> <widths, comma-separated> <label>=<path> [<label>=<path> ...]
//
// Pages load in the order given, at each width, in one browser, so a path that picks a project
// (/?project=...) sets the cookie for the paths after it. Prints one JSON line keyed by width, then label:
// { vw, docW, title, proj, select, tools, picked, tabs } with each box as {left, right, top, bottom, height, display}.
// With SHOTS set to a directory, also saves <label>-<width>.png there.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const [base, widthList, ...pages] = process.argv.slice(2);
const widths = widthList.split(",").map(Number);
const { chrome, profile, exited, cleanup } = spawnThrowawayChrome({ prefix: "projbar-", timeoutMs: 120000 });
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
		return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, height: r.height, display: getComputedStyle(el).display };
	};
	const select = document.querySelector(".proj select");
	const strip = document.querySelector(".bar .tabs");
	return {
		vw: innerWidth, docW: document.documentElement.scrollWidth,
		title: box(".bar-in > .lead > :first-child"), proj: box(".proj"), select: box(".proj select"),
		tools: box(".bar-in > .tools"), picked: select ? select.selectedOptions[0].textContent : null,
		tabs: { ...box(".bar .tabs"), scrollWidth: strip.scrollWidth, clientWidth: strip.clientWidth },
	};
})()`;

await send("Page.enable");
const results = {};
for (const width of widths) {
	await send("Emulation.setDeviceMetricsOverride", { width, height: 800, deviceScaleFactor: 2, mobile: width < 768 });
	results[width] = {};
	for (const page of pages) {
		const [label, path] = page.split(/=(.*)/s);
		const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
		await send("Page.navigate", { url: base + path });
		await loaded;
		await sleep(200);
		results[width][label] = await evaluate(MEASURE);
		if (process.env.SHOTS) {
			const shot = await send("Page.captureScreenshot", { format: "png", clip: { x: 0, y: 0, width, height: 400, scale: 1 } });
			writeFileSync(join(process.env.SHOTS, `${label}-${width}.png`), Buffer.from(shot.result.data, "base64"));
		}
	}
}
console.log(JSON.stringify(results));

ws.close();
chrome.kill("SIGTERM");
await exited;
cleanup();
process.exit(0);
