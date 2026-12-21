// Loads the feed at phone and desktop widths and measures the list toolbar and first row.
//
//   node toolbar.mjs <feed-url> [<width> ...]
//
// Prints one JSON line keyed by width: { vw, vh, docW, bar, toolbar, controls, firstRow }.
// With SHOTS set to a directory, also saves toolbar-<width>.png and toolbar-dark-<width>.png there.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const [url, ...rest] = process.argv.slice(2);
const widths = (rest.length ? rest : ["390", "1280"]).map(Number);
const { chrome, profile, exited, cleanup } = spawnThrowawayChrome({ prefix: "toolbar-", timeoutMs: 80000 });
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
		return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
	};
	const controls = [...document.querySelectorAll(".toolbar .tb-ctl, .toolbar .filt summary")].map((el) => {
		const r = el.getBoundingClientRect();
		const x = (r.left + r.right) / 2;
		const target = el.tagName === "SUMMARY" ? el : el.querySelector("select");
		const hitAbove = document.elementFromPoint(x, r.top - 3)?.closest("summary, label") === el;
		const hitBelow = document.elementFromPoint(x, r.bottom + 3)?.closest("summary, label") === el;
		return {
			tag: el.tagName, name: target?.name || "filters",
			left: r.left, right: r.right, top: r.top, bottom: r.bottom, height: r.height,
			hitAbove, hitBelow,
		};
	});
	return {
		vw: innerWidth, vh: innerHeight, docW: document.documentElement.scrollWidth,
		bar: box("header.bar"),
		toolbar: box(".toolbar"),
		controls,
		firstRow: box(".list .row"),
	};
})()`;

const MEASURE_FILTER = `(() => {
	const filt = document.querySelector(".filt");
	filt.open = true;
	const r = filt.querySelector("form").getBoundingClientRect();
	return { left: r.left, right: r.right, top: r.top, bottom: r.bottom };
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
	const m = await evaluate(MEASURE);
	if (process.env.SHOTS) {
		const shot = await send("Page.captureScreenshot", { format: "png" });
		writeFileSync(join(process.env.SHOTS, `feed-${width}.png`), Buffer.from(shot.result.data, "base64"));
		await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
		await sleep(100);
		const darkShot = await send("Page.captureScreenshot", { format: "png" });
		writeFileSync(join(process.env.SHOTS, `feed-${width}-dark.png`), Buffer.from(darkShot.result.data, "base64"));
		await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });
	}
	m.filterPopover = await evaluate(MEASURE_FILTER);
	if (process.env.SHOTS && width === 390) {
		const fShot = await send("Page.captureScreenshot", { format: "png" });
		writeFileSync(join(process.env.SHOTS, `filter-open-${width}.png`), Buffer.from(fShot.result.data, "base64"));
	}
	if (process.env.SHOTS) {
		const groupedLoaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
		await send("Page.navigate", { url: url + (url.includes("?") ? "&" : "?") + "group=topic" });
		await groupedLoaded;
		await sleep(200);
		const gShot = await send("Page.captureScreenshot", { format: "png" });
		writeFileSync(join(process.env.SHOTS, `feed-topic-${width}.png`), Buffer.from(gShot.result.data, "base64"));
	}
	results[width] = m;
}
console.log(JSON.stringify(results));

ws.close();
chrome.kill("SIGTERM");
await exited;
cleanup();
process.exit(0);
