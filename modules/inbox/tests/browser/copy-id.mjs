// Drives the inbox feed and entry page in headless Chrome to verify copyable entry ids:
// fit at 390px and 1280px, valid markup, click isolation, secure clipboard and non-secure execCommand fallback.
//
//   node copy-id.mjs <feed-url> <entry-url>
//
// Prints one JSON line with measured layout and copy behavior results.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const [feedUrl, entryUrl] = process.argv.slice(2);
const { chrome, profile, exited, cleanup } = spawnThrowawayChrome({ prefix: "copy-id-", timeoutMs: 80000 });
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

const navigate = async (url, width) => {
	const height = width < 760 ? 844 : 900;
	await send("Emulation.setDeviceMetricsOverride", {
		width, height, deviceScaleFactor: width < 760 ? 2 : 1, mobile: width < 760,
	});
	await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });
	const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
	await send("Page.navigate", { url });
	await loaded;
	await sleep(200);
};

const clickAt = async (x, y) => {
	await send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
	await send("Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: 1 });
	await send("Input.dispatchMouseEvent", { type: "mouseReleased", x, y, button: "left", clickCount: 1 });
	await sleep(100);
};

const measureLayout = async () => evaluate(`(() => {
	const items = [...document.querySelectorAll("li.item")].map((li) => {
		const body = li.querySelector(".row-body").getBoundingClientRect();
		const buttons = [...li.querySelectorAll(".copy-id")].map((btn) => {
			const r = btn.getBoundingClientRect();
			const after = getComputedStyle(btn, "::after");
			const hitTop = parseFloat(after.top) || 0;
			const hitBottom = parseFloat(after.bottom) || 0;
			const hitHeight = r.height - hitTop - hitBottom;
			const idSpan = btn.querySelector(".id");
			const idStyle = getComputedStyle(idSpan);
			return {
				id: btn.dataset.copy,
				left: r.left,
				right: r.right,
				height: r.height,
				hitHeight,
				fontFamily: idStyle.fontFamily,
				bodyRight: body.right,
			};
		});
		return { buttons };
	});
	const nestedInteractive = document.querySelectorAll(
		"a.row a, a.row button, a.row input, a.row select, a.row textarea, a.row [tabindex]"
	).length;
	return { vw: innerWidth, docW: document.documentElement.scrollWidth, items, nestedInteractive };
})()`);

await send("Page.enable");

const layouts = {};
for (const width of [390, 1280]) {
	await navigate(feedUrl, width);
	layouts[width] = await measureLayout();
}

// 1. Secure-context copy on feed row at 1280px.
await evaluate(`(() => {
	window.__copied = [];
	const orig = navigator.clipboard?.writeText?.bind(navigator.clipboard);
	Object.defineProperty(navigator, "clipboard", {
		configurable: true,
		value: {
			writeText: async (text) => {
				window.__copied.push(text);
				if (orig) { try { await orig(text); } catch (e) {} }
			},
		},
	});
})()`);

const firstFeedBtn = await evaluate(`(() => {
	const btn = document.querySelector("li.item .copy-id");
	btn.scrollIntoView({ block: "center" });
	const r = btn.getBoundingClientRect();
	return { x: r.left + r.width / 2, y: r.top + r.height / 2, id: btn.dataset.copy };
})()`);
await clickAt(firstFeedBtn.x, firstFeedBtn.y);
const secureFeed = await evaluate(`(() => {
	const li = document.querySelector("li.item");
	const btn = li.querySelector(".copy-id");
	const ok = btn.querySelector(".copy-ok");
	return {
		url: location.href,
		checked: li.querySelector("input[type=checkbox]").checked,
		copied: window.__copied,
		hasCopiedClass: btn.classList.contains("copied"),
		okText: ok.textContent.trim(),
		okShown: getComputedStyle(ok).display !== "none",
		statusText: document.getElementById("copy-status").textContent,
	};
})()`);

// 2. Non-secure fallback on feed row (navigator.clipboard unavailable, isSecureContext false).
await navigate(feedUrl, 390);
await evaluate(`(() => {
	Object.defineProperty(navigator, "clipboard", { configurable: true, get: () => undefined });
	Object.defineProperty(window, "isSecureContext", { configurable: true, get: () => false });
	window.__execCalls = [];
	const origExec = document.execCommand.bind(document);
	document.execCommand = (cmd, ...rest) => {
		const el = document.activeElement;
		const selected = el && typeof el.value === "string"
			? el.value.slice(el.selectionStart, el.selectionEnd)
			: (window.getSelection()?.toString() || "");
		const ok = origExec(cmd, ...rest);
		window.__execCalls.push({ cmd, ok, selected });
		return ok;
	};
})()`);

const clusterSecondBtn = await evaluate(`(() => {
	const cluster = document.querySelector("li.item:has(p.blocked)");
	const btns = [...cluster.querySelectorAll(".copy-id")];
	const btn = btns[1];
	btn.scrollIntoView({ block: "center" });
	const r = btn.getBoundingClientRect();
	return { x: r.left + r.width / 2, y: r.top + r.height / 2, id: btn.dataset.copy, count: btns.length };
})()`);
await clickAt(clusterSecondBtn.x, clusterSecondBtn.y);
const fallbackFeed = await evaluate(`(() => {
	const cluster = document.querySelector("li.item:has(p.blocked)");
	const btn = cluster.querySelectorAll(".copy-id")[1];
	return {
		url: location.href,
		checked: cluster.querySelector("input[type=checkbox]").checked,
		execCalls: window.__execCalls,
		hasCopiedClass: btn.classList.contains("copied"),
		statusText: document.getElementById("copy-status").textContent,
	};
})()`);

// 3. Entry page header and side-pane copy controls at 1280px.
await navigate(entryUrl, 1280);
await evaluate(`(() => {
	Object.defineProperty(navigator, "clipboard", { configurable: true, get: () => undefined });
	Object.defineProperty(window, "isSecureContext", { configurable: true, get: () => false });
	window.__execCalls = [];
	const origExec = document.execCommand.bind(document);
	document.execCommand = (cmd, ...rest) => {
		const el = document.activeElement;
		const selected = el && typeof el.value === "string"
			? el.value.slice(el.selectionStart, el.selectionEnd)
			: (window.getSelection()?.toString() || "");
		const ok = origExec(cmd, ...rest);
		window.__execCalls.push({ cmd, ok, selected });
		return ok;
	};
})()`);
const entryLayout = await measureLayout();
const metaBtn = await evaluate(`(() => {
	const btn = document.querySelector(".meta.sub .copy-id");
	const r = btn.getBoundingClientRect();
	return { x: r.left + r.width / 2, y: r.top + r.height / 2, id: btn.dataset.copy, right: r.right, vw: innerWidth };
})()`);
await clickAt(metaBtn.x, metaBtn.y);
const metaCopied = await evaluate(`(() => ({
	url: location.href,
	hasCopiedClass: document.querySelector(".meta.sub .copy-id").classList.contains("copied"),
	execCalls: window.__execCalls.slice(),
}))()`);

const paneBtn = await evaluate(`(() => {
	const btn = document.querySelector(".pane li.item:not(:has(.row[aria-current='page'])) .copy-id");
	btn.scrollIntoView({ block: "center" });
	const r = btn.getBoundingClientRect();
	return { x: r.left + r.width / 2, y: r.top + r.height / 2, id: btn.dataset.copy };
})()`);
await clickAt(paneBtn.x, paneBtn.y);
const paneCopied = await evaluate(`(() => ({
	url: location.href,
	hasCopiedClass: document.querySelector(".pane li.item:not(:has(.row[aria-current='page'])) .copy-id").classList.contains("copied"),
	execCalls: window.__execCalls.slice(),
}))()`);

console.log(JSON.stringify({
	layouts,
	firstFeedBtn,
	secureFeed,
	clusterSecondBtn,
	fallbackFeed,
	entryLayout,
	metaBtn,
	metaCopied,
	paneBtn,
	paneCopied,
}));

ws.close();
chrome.kill("SIGTERM");
await exited;
cleanup();
process.exit(0);
