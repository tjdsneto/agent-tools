// Drives a change's diff page side by side in throwaway headless Chrome for test_change_browser.py (0193).
//
//   node change_split.mjs <diff-page-url>
//
// At 1280px with ?view=split: taps a.py line 5 on the old side and saves "old side", taps line 30 on
// the new side and saves "new side", reloads, follows the file tree, closes it and reloads. Then opens
// ?view=unified, and the split page again at 390px, where the unified table shows.
// Prints what the page showed at each step as JSON.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const url = process.argv[2];
const { profile, cleanup } = spawnThrowawayChrome({ prefix: "change-split-", timeoutMs: 40000 });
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
const width = (w, h = 900) => send("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 1, mobile: w < 700 });
async function open(to) {
	const loaded = loadOf();
	await send("Page.navigate", { url: to });
	await loaded;
	await sleep(300);
}
async function reload() {
	const loaded = loadOf();
	await send("Page.reload");
	await loaded;
	await sleep(300);
}
const fit = () => evaluate("({w: innerWidth, sw: document.documentElement.scrollWidth})");
const listed = () => evaluate("[...document.querySelectorAll('#cmt-list li')].map((li) => li.textContent)");
// Where a box or card sits in its row, by what the reader sees: the left half (old), the right half
// (new), or across the whole table.
const HALF = "const half = (td) => { const t = td.closest('table').getBoundingClientRect(), r = td.getBoundingClientRect();"
	+ " return r.width > t.width * 0.75 ? 'across' : r.right <= t.left + t.width / 2 + 1 ? 'old' : r.left >= t.left + t.width / 2 - 1 ? 'new' : 'middle'; };";
// The comment cards a reader can see: the table they are in, the half that holds them, their text.
const cards = () => evaluate(
	`(() => { ${HALF} return [...document.querySelectorAll('tr.cmt')].filter((r) => r.getClientRects().length).map((r) => {`
	+ " const td = r.querySelector('.cmt-tx').closest('td'); return [r.closest('table').classList.contains('sbs') ? 'sbs' : 'uni',"
	+ " half(td), r.querySelector('.cmt-tx').textContent]; }); })()",
);
// Which table holds the card a #c-<id> link lands on.
const idsIn = () => evaluate(
	"[...document.querySelectorAll('tr.cmt[id]')].map((r) => r.closest('table').classList.contains('sbs') ? 'sbs' : 'uni')",
);
async function comment(side, line, text) {
	await evaluate(
		`document.querySelector('details#f-1 table.dt.sbs button.lno[data-side="${side}"][data-line="${line}"]').click()`,
	);
	const at = await evaluate(
		`(() => { ${HALF} const r = document.querySelector('table.dt.sbs tr.cbox'); if (!r) return null;`
		+ " const td = r.querySelector('.cbox-at').closest('td'); return [half(td), td.querySelector('.cbox-at').textContent]; })()",
	);
	const selected = await evaluate(
		`[...document.querySelectorAll('table.dt.sbs tr.ln.sel-${side}')].map((r) => Number(r.dataset.${side}))`,
	);
	const before = (await listed()).length;
	await evaluate(
		`(() => { const t = document.querySelector('tr.cbox textarea'); t.value = ${JSON.stringify(text)};`
		+ " document.querySelector('tr.cbox [data-save]').click(); })()",
	);
	for (let i = 0; i < 50 && (await listed()).length === before; i++) await sleep(100);
	return { at, selected };
}
const marked = () => evaluate(
	"(() => { const a = document.querySelector('#ftree a.on'); return a ? [a.dataset.f, a.getAttribute('aria-current')] : null; })()",
);

await send("Page.enable");
await width(1280);
await open(url + "?view=split");
const opened = await fit();
const shown = await evaluate(
	"({uni: !!document.querySelector('details#f-1 table.dt.uni').getClientRects().length,"
	+ " sbs: !!document.querySelector('details#f-1 table.dt.sbs').getClientRects().length,"
	+ " tree: !!document.getElementById('ftree').getClientRects().length})",
);
const old5 = await comment("old", 5, "old side");
const new30 = await comment("new", 30, "new side");
const saved = await listed();
const split = await cards();
const splitIds = await idsIn();
const withCards = await fit();

await reload();
const reloaded = await cards();
const treeTop = await marked();
// A short window, so the page can scroll b.md's diff to the top.
await width(1280, 500);
await sleep(200);
await evaluate("window.scrollTo(0, document.getElementById('f-2').getBoundingClientRect().top + scrollY - 60)");
await sleep(400);
const treeAtB = await marked();
await evaluate("document.querySelector('.ft-toggle').click()");
await sleep(100);
const closed = await evaluate(
	"({off: document.querySelector('.chg-body').classList.contains('ft-off'), tree: !!document.getElementById('ftree').getClientRects().length,"
	+ " expanded: document.querySelector('.ft-toggle').getAttribute('aria-expanded'), list: !!document.querySelector('.chg-flist').getClientRects().length})",
);
await width(1280);
await reload();
const closedAfterReload = await evaluate("document.querySelector('.chg-body').classList.contains('ft-off')");

// 0194: the Changes tab starts with the feed list hidden; List opens it, for this tab only.
const PANE = "({collapsed: document.body.classList.contains('pane-collapsed'), pane: !!document.getElementById('inbox-pane').getClientRects().length,"
	+ " tab: document.querySelector('.etabs [aria-current]').textContent.trim().split(/\\s/)[0],"
	+ " changesKey: localStorage.getItem('inbox-pane-changes'), entryKey: localStorage.getItem('inbox-pane')})";
const paneAtOpen = await evaluate(PANE);
await evaluate("document.querySelector('.pane-toggle').click()");
await sleep(100);
const paneOpened = await evaluate(PANE);
await reload();
const paneAfterReload = await evaluate(PANE);
// A store change offers the reload instead of reloading the diff under its reader.
await evaluate("window.__kept = 1; if (!open) es.dispatchEvent(new MessageEvent('message')); es.dispatchEvent(new MessageEvent('message'))");
await sleep(500);
const storeChange = await evaluate("({kept: window.__kept === 1, offered: !document.getElementById('stale').hidden})");
await evaluate("document.querySelector('.pane-toggle').click()");

await open(url + "?view=unified");
const unified = await cards();
const unifiedTables = await evaluate("document.querySelectorAll('table.dt.sbs').length");

await width(390);
await open(url + "?view=split");
const phone = await cards();
const phoneIds = await idsIn();
const phoneFit = await fit();

console.log(JSON.stringify({
	opened, shown, old5, new30, saved, split, splitIds, withCards, reloaded, treeTop, treeAtB,
	closed, closedAfterReload, paneAtOpen, paneOpened, paneAfterReload, storeChange,
	unified, unifiedTables, phone, phoneIds, phoneFit,
}));
cleanup();
process.exit(0);
