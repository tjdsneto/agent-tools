// Drives a change's diff page in throwaway headless Chrome for test_change_browser.py.
//
//   node change.mjs <diff-page-url> <width> [file-index] [line]
//
// Taps line 5 then line 7 of a.py (new side) on the default All changes page, writes "why this?",
// saves, reloads, and presses Request changes with no note. With a file index and a line, taps
// that one line instead and stops after the reload, so a per-commit page can be checked.
// Prints what the page showed at each step as JSON.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const url = process.argv[2];
const width = Number(process.argv[3] || 390);
const fileIndex = process.argv[4] || "1";
const onlyLine = process.argv[5] ? Number(process.argv[5]) : null;
const { profile, cleanup } = spawnThrowawayChrome({ prefix: "change-", timeoutMs: 40000 });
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
const loadOf = () => new Promise((resolve) => {
	const w = { method: "Page.loadEventFired", resolve };
	waiters.push(w);
});
const fit = () => evaluate("({w: innerWidth, sw: document.documentElement.scrollWidth})");
const listed = () => evaluate("[...document.querySelectorAll('#cmt-list li')].map((li) => li.textContent)");

await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: width < 700 });
let loaded = loadOf();
await send("Page.navigate", { url });
await loaded;
await sleep(300);
const opened = await fit();

const tap = (n) => evaluate(
	`document.querySelector('details#f-${fileIndex} button.lno[data-side="new"][data-line="${n}"]').click()`,
);
if (onlyLine) await tap(onlyLine);
else { await tap(5); await tap(7); }
const selected = await evaluate(
	`[...document.querySelectorAll('details#f-${fileIndex} tr.ln.sel')].map((r) => Number(r.dataset.new))`,
);
const boxAt = await evaluate("document.querySelector('tr.cbox .cbox-at')?.textContent");
const withBox = await fit();
await evaluate(
	"(() => { const t = document.querySelector('tr.cbox textarea'); t.value = 'why this?';"
	+ " document.querySelector('tr.cbox [data-save]').click(); })()",
);
let saved = [];
for (let i = 0; i < 50 && !saved.length; i++) {
	await sleep(100);
	saved = await listed();
}
const card = await evaluate("document.querySelector('tr.cmt .cmt-at')?.textContent");
const withCard = await fit();

loaded = loadOf();
await send("Page.reload");
await loaded;
await sleep(300);
const reloaded = await listed();
const cardAfterReload = await evaluate("document.querySelector('tr.cmt .cmt-tx')?.textContent");
const reloadFit = await fit();

let landed = null;
if (!onlyLine) {
	loaded = loadOf();
	await evaluate("document.querySelector('form.chg-answer button[value=revise]').click()");
	await loaded;
	await sleep(200);
	landed = await evaluate("location.pathname");
}

console.log(JSON.stringify({ opened, selected, boxAt, withBox, saved, card, withCard, reloaded, cardAfterReload, reloadFit, landed }));
cleanup();
process.exit(0);
