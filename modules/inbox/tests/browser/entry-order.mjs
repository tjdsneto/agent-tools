// Loads an open question's entry page at phone and desktop widths and measures what is above the fold.
//
//   node entry-order.mjs <entry-url> [<width> ...]
//
// Prints one JSON line: { widths: { <width>: { vw, vh, firstOpt, send, bg, tabsShown, dismiss, menu } }, pressE }.
// pressE is where the page went after pressing E at the last width and accepting the withdraw confirm.
// With SHOTS set to a directory, also saves entry-<width>.png (and entry-menu-<width>.png with the "…" menu open).
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const [url, ...rest] = process.argv.slice(2);
const widths = (rest.length ? rest : ["390", "1280"]).map(Number);
const { chrome, profile, exited, cleanup } = spawnThrowawayChrome({ prefix: "entry-order-", timeoutMs: 80000 });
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
let dialogs = 0;
ws.addEventListener("message", (ev) => {
	const msg = JSON.parse(ev.data);
	if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
	else if (msg.method === "Page.javascriptDialogOpening") {
		dialogs += 1;
		ws.send(JSON.stringify({ id: ++nextId, method: "Page.handleJavaScriptDialog", params: { accept: true } }));
	} else if (msg.method) waiters.filter((x) => x.method === msg.method).forEach((x) => x.resolve(msg));
});
const send = (method, params = {}) => new Promise((resolve) => {
	const id = ++nextId;
	pending.set(id, resolve);
	ws.send(JSON.stringify({ id, method, params }));
});
const evaluate = async (expression) =>
	(await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result.result.value;
const shoot = async (name, full = false) => {
	if (!process.env.SHOTS) return;
	const params = { format: "png" };
	if (full) {
		const { cssContentSize: size } = (await send("Page.getLayoutMetrics")).result;
		Object.assign(params, { captureBeyondViewport: true, clip: { x: 0, y: 0, width: size.width, height: size.height, scale: 1 } });
	}
	const shot = await send("Page.captureScreenshot", params);
	writeFileSync(join(process.env.SHOTS, name), Buffer.from(shot.result.data, "base64"));
};

const MEASURE = `(() => {
	const box = (el) => {
		if (!el) return null;
		const r = el.getBoundingClientRect();
		return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
	};
	// checkVisibility: a button in a closed <details> still has client rects in Chrome, but is not rendered.
	const shown = (el) => !!el && el.checkVisibility({ contentVisibilityAuto: true });
	const bg = document.querySelector("details.bg");
	const dismiss = document.querySelector("[data-dismiss]");
	const menu = document.querySelector(".bar .more-menu");
	const opts = [...document.querySelectorAll("form .opt")];
	return {
		vw: innerWidth, vh: innerHeight, docW: document.documentElement.scrollWidth,
		bar: box(document.querySelector("header.bar")),
		firstOpt: box(opts[0]),
		firstOptText: opts[0] ? opts[0].textContent : null,
		send: box(document.querySelector("form .send .btn.primary") || document.querySelector("form .btn.primary")),
		bg: bg ? {
			open: bg.open,
			label: bg.querySelector("summary").textContent,
			text: bg.textContent,
			hasFrame: !!bg.querySelector(".frame iframe"),
			top: bg.getBoundingClientRect().top,
		} : null,
		frameHeight: document.querySelector(".frame iframe")?.getBoundingClientRect().height ?? null,
		formTop: box(document.querySelector('form[action*="/answer"]'))?.top ?? null,
		tabsShown: shown(document.querySelector(".bar .tabs")),
		dismiss: dismiss ? { inMenu: !!dismiss.closest(".bar .more-menu"), shown: shown(dismiss) } : null,
		menu: box(menu),
		chipLineDismiss: !!document.querySelector(".meta.sub form.drop, .meta.sub [data-dismiss]"),
	};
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
	await sleep(400);
	const m = await evaluate(MEASURE);
	await shoot(`entry-${width}.png`);
	await shoot(`entry-full-${width}.png`, true);
	// Open the "…" menu and measure the Dismiss item inside it.
	m.menuOpen = await evaluate(`(() => {
		const menu = document.querySelector(".bar .more-menu");
		if (!menu) return null;
		menu.open = true;
		const b = menu.querySelector("[data-dismiss]");
		const r = b ? b.getBoundingClientRect() : null;
		return r ? { left: r.left, right: r.right, top: r.top, bottom: r.bottom, height: r.height, shown: r.width > 0 } : null;
	})()`);
	await shoot(`entry-menu-${width}.png`);
	if (m.bg && !m.bg.open) {
		await evaluate(`(() => { document.querySelector(".bar .more-menu").open = false; document.querySelector("details.bg > summary").click(); })()`);
		await sleep(1500);
		m.openedFrameHeight = await evaluate(`document.querySelector("details.bg .frame iframe").getBoundingClientRect().height`);
		await shoot(`entry-bg-open-full-${width}.png`, true);
	}
	results[width] = m;
}

// E presses Dismiss even though the button sits in a closed menu. A live question asks first; accept it.
const reloaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
await send("Page.navigate", { url });
await reloaded;
await sleep(300);
await evaluate(`document.querySelector(".bar .more-menu") && (document.querySelector(".bar .more-menu").open = false)`);
const left = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
await send("Input.dispatchKeyEvent", { type: "keyDown", key: "e", code: "KeyE", text: "e" });
await send("Input.dispatchKeyEvent", { type: "keyUp", key: "e", code: "KeyE" });
const went = await Promise.race([left.then(() => true), sleep(8000).then(() => false)]);
const pressE = { navigated: went, dialogs, at: went ? await evaluate("location.pathname + location.search") : null };
console.log(JSON.stringify({ widths: results, pressE }));

ws.close();
chrome.kill("SIGTERM");
await exited;
cleanup();
process.exit(0);
