// Drives the feed and entry side-pane in headless Chrome to verify full-item hover,
// checkbox/pill interaction, and side-pane current-entry highlighting.
//
//   node row-hover.mjs <feed-url> <entry-url>
//
// Prints one JSON line with measured colours and interaction states.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const [feedUrl, entryUrl] = process.argv.slice(2);
const { chrome, profile, exited, cleanup } = spawnThrowawayChrome({ prefix: "row-hover-", timeoutMs: 80000 });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

let port;
for (let i = 0; i < 300 && !port; i++) {
	const file = join(profile, "DevToolsActivePort");
	if (existsSync(file)) port = readFileSync(file, "utf8").split("\n")[0].trim();
	else await sleep(100);
}
if (!port) throw new Error("Chrome DevToolsActivePort did not appear");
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
const evaluate = async (expression) => {
	const reply = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
	if (reply.result?.exceptionDetails) {
		throw new Error(reply.result.exceptionDetails.exception?.description || reply.result.exceptionDetails.text);
	}
	return reply.result.result.value;
};

const navigate = async (url, width, height = 900) => {
	await send("Emulation.setDeviceMetricsOverride", {
		width, height, deviceScaleFactor: 1, mobile: width < 600,
	});
	await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });
	const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
	await send("Page.navigate", { url });
	await loaded;
	await sleep(200);
};

const moveTo = async (x, y) => {
	await send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
	await sleep(60);
};

const clickAt = async (x, y) => {
	await send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
	await send("Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: 1 });
	await send("Input.dispatchMouseEvent", { type: "mouseReleased", x, y, button: "left", clickCount: 1 });
	await sleep(60);
};

const centerOf = async (selector) => evaluate(`(() => {
	const el = document.querySelector(${JSON.stringify(selector)});
	if (!el) return null;
	el.scrollIntoView({ block: "center" });
	const r = el.getBoundingClientRect();
	return { x: r.left + r.width / 2, y: r.top + r.height / 2, left: r.left, right: r.right, width: r.width };
})()`);

const styleOf = async (selector) => evaluate(`(() => {
	const el = document.querySelector(${JSON.stringify(selector)});
	if (!el) return null;
	const cs = getComputedStyle(el);
	const r = el.getBoundingClientRect();
	return {
		bg: cs.backgroundColor,
		borderTop: cs.borderTopColor,
		boxShadow: cs.boxShadow,
		width: r.width,
	};
})()`);

await send("Page.enable");
await navigate(feedUrl, 1280);
await moveTo(1, 1);

const listWidth = await evaluate("document.querySelector('.list').getBoundingClientRect().width");
const tokens = await evaluate(`(() => {
	const probe = (val) => {
		const d = document.createElement('div');
		d.style.color = val;
		document.body.appendChild(d);
		const c = getComputedStyle(d).color;
		d.remove();
		return c;
	};
	return { surf: probe('var(--surf)'), line: probe('var(--line)'), accent: probe('var(--accent)') };
})()`);

const itemSel = 'li.item:has(a.origin-pill)';
const restItem = await styleOf(itemSel);

const pickPos = await centerOf(`${itemSel} label.pick`);
await moveTo(pickPos.x, pickPos.y);
const hoverPick = {
	item: await styleOf(itemSel),
	pick: await styleOf(`${itemSel} label.pick`),
	kb: await styleOf(`${itemSel} .kb`),
};

await clickAt(pickPos.x, pickPos.y);
const checkedAfterClick = await evaluate(`document.querySelector(${JSON.stringify(`${itemSel} input[type="checkbox"]`)}).checked`);
// Uncheck so batch bar stays out of the way and move away.
await clickAt(pickPos.x, pickPos.y);

const rowPos = await centerOf(`${itemSel} a.row`);
await moveTo(rowPos.x, rowPos.y);
const hoverRow = {
	item: await styleOf(itemSel),
	kb: await styleOf(`${itemSel} .kb`),
};

const pillPos = await centerOf(`${itemSel} a.origin-pill`);
await moveTo(pillPos.x, pillPos.y);
const hoverPill = {
	item: await styleOf(itemSel),
	pill: await styleOf(`${itemSel} a.origin-pill`),
	kb: await styleOf(`${itemSel} .kb`),
};

const clusterSel = 'li.item:has(p.blocked)';
const blockedPos = await centerOf(`${clusterSel} p.blocked`);
await moveTo(blockedPos.x, blockedPos.y);
const hoverBlocked = {
	item: await styleOf(clusterSel),
	kb: await styleOf(`${clusterSel} .kb`),
};

const plainSel = 'li.item:not(:has(.origin-pill)):not(:has(p.blocked))';
const plainPickPos = await centerOf(`${plainSel} label.pick`);
await moveTo(plainPickPos.x, plainPickPos.y);
const hoverPlain = {
	item: await styleOf(plainSel),
	kb: await styleOf(`${plainSel} .kb`),
};

// Side-pane at 1280px (desktop split view).
await navigate(entryUrl, 1280);
await moveTo(1, 1);
const currentSel = '.pane li.item:has(.row[aria-current="page"])';
const otherSel = '.pane li.item:not(:has(.row[aria-current="page"]))';
const paneCurrentRest = {
	rowBody: await styleOf(`${currentSel} .row-body`),
	kb: await styleOf(`${currentSel} .kb`),
};
const currentPos = await centerOf(`${currentSel} a.row`);
await moveTo(currentPos.x, currentPos.y);
const paneCurrentHover = {
	item: await styleOf(currentSel),
	rowBody: await styleOf(`${currentSel} .row-body`),
	kb: await styleOf(`${currentSel} .kb`),
};
const otherPos = await centerOf(`${otherSel} a.row`);
await moveTo(otherPos.x, otherPos.y);
const paneOtherHover = {
	item: await styleOf(otherSel),
	kb: await styleOf(`${otherSel} .kb`),
};

// Side-pane drawer at 800px.
await navigate(entryUrl, 800);
await evaluate("document.querySelector('.pane-toggle').click()");
await sleep(100);
const drawerCurPos = await centerOf(`${currentSel} a.row`);
await moveTo(drawerCurPos.x, drawerCurPos.y);
const drawerCurrentHover = {
	rowBody: await styleOf(`${currentSel} .row-body`),
	kb: await styleOf(`${currentSel} .kb`),
};

console.log(JSON.stringify({
	listWidth,
	tokens,
	restItem,
	hoverPick,
	checkedAfterClick,
	hoverRow,
	hoverPill,
	hoverBlocked,
	hoverPlain,
	paneCurrentRest,
	paneCurrentHover,
	paneOtherHover,
	drawerCurrentHover,
}));

ws.close();
chrome.kill("SIGTERM");
await exited;
cleanup();
process.exit(0);
