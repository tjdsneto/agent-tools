// Drives one entry page with image attachments in throwaway headless Chrome for test_images_browser.py.
//
//   node images.mjs <entry-url> <frame-url> full   frame height follows width; an image opens in the viewer
//   node images.mjs <entry-url> - fail             the frame host is down: the page says so
//
// Prints one JSON line.
import { spawnThrowawayChrome, until } from "./throwaway-chrome.mjs";

const [url, frameUrl, mode] = process.argv.slice(2);
const { chrome, debuggingPort, cleanup } = spawnThrowawayChrome({ prefix: "images-" });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const port = await debuggingPort();
const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((resolve) => ws.addEventListener("open", resolve));
let nextId = 0;
const pending = new Map();
const waiters = [];
const errors = [];
ws.addEventListener("message", (ev) => {
	const msg = JSON.parse(ev.data);
	if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
	else if (msg.method) {
		if (msg.method === "Runtime.exceptionThrown") errors.push(msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text);
		waiters.filter((x) => x.method === msg.method).forEach((x) => x.resolve(msg));
	}
});
const send = (method, params = {}) => new Promise((resolve) => {
	const id = ++nextId;
	pending.set(id, resolve);
	ws.send(JSON.stringify({ id, method, params }));
});
const evaluate = async (expression) =>
	(await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result.result.value;
const navigate = async (to) => {
	const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
	await send("Page.navigate", { url: to });
	await loaded;
};
const viewport = (width) => send("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: width < 600 });
const frameHeight = () => evaluate("Math.round(document.querySelector('.frame iframe').getBoundingClientRect().height)");
// Waits until the frame's height stops changing, then returns it.
const settled = () => until(async () => {
	const before = await frameHeight();
	await sleep(150);
	const after = await frameHeight();
	return after > 0 && after === before ? after : 0;
});
const failShown = () => evaluate("(() => { const p = document.querySelector('.frame-fail'); return p ? !p.hidden && p.getBoundingClientRect().height > 0 : null; })()");

await send("Page.enable");
await send("Runtime.enable");
const out = {};

if (mode === "fail") {
	await viewport(390);
	await navigate(url);
	out.shownAt1s = await failShown();
	await sleep(6000);
	out.shownAt6s = await failShown();
	out.text = await evaluate("document.querySelector('.frame-fail').textContent");
	out.links = await evaluate("[...document.querySelectorAll('.frame-fail a')].map((a) => a.textContent)");
} else {
	// The frame alone, as its own tab: its script must not throw.
	await viewport(1280);
	await navigate(frameUrl);
	await sleep(500);
	out.frameErrors = errors.splice(0);

	await navigate(url);
	out.wide = await settled();
	await viewport(390);
	out.narrow = await settled();
	await viewport(1280);
	out.wideAgain = await settled();
	await sleep(5500);
	out.failShownWhenHealthy = await failShown();

	// Tap the first image inside the frame, at phone width.
	await viewport(390);
	await settled();
	const box = await evaluate(
		"(() => { const f = document.querySelector('.frame iframe'); f.scrollIntoView({block: 'start'});"
		+ " const r = f.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + 60}; })()",
	);
	await sleep(200);
	for (const type of ["mousePressed", "mouseReleased"]) {
		await send("Input.dispatchMouseEvent", { type, x: box.x, y: box.y, button: "left", clickCount: 1 });
	}
	const viewer = await until(() => evaluate(
		"(() => { const d = document.querySelector('dialog.viewer'); const img = d.querySelector('.viewer-pic img');"
		+ " const body = d.querySelector('.viewer-body'); const r = d.getBoundingClientRect();"
		+ " return { open: d.open, image: d.classList.contains('is-image'), name: d.querySelector('.viewer-name').textContent,"
		+ " src: img.getAttribute('src') || '', natural: img.naturalWidth, shown: Math.round(img.getBoundingClientRect().width),"
		+ " scrolls: body.scrollWidth > body.clientWidth, left: r.left, right: r.right, textHidden: d.querySelector('.viewer-text').hidden,"
		+ " openHref: d.querySelector('.viewer-open').getAttribute('href') }; })()",
	), (seen) => seen.open && seen.natural);
	out.viewer = viewer;
	// A tap on the image fits it to the window.
	await evaluate("document.querySelector('.viewer-pic img').click()");
	await sleep(100);
	out.fitted = await evaluate(
		"(() => { const d = document.querySelector('dialog.viewer'); return { shown: Math.round(d.querySelector('.viewer-pic img').getBoundingClientRect().width),"
		+ " body: d.querySelector('.viewer-body').clientWidth, info: d.querySelector('.viewer-info').textContent }; })()",
	);
	// On a desktop the same screenshot opens fitted: fitting it there keeps it readable.
	await evaluate("document.querySelector('dialog.viewer').close()");
	await viewport(1280);
	await sleep(200);
	await evaluate("document.querySelector('.unplaced a[data-image]').click()");
	const desktop = await until(() => evaluate(
		"(() => { const d = document.querySelector('dialog.viewer'); const img = d.querySelector('.viewer-pic img');"
		+ " return { open: d.open, natural: img.naturalWidth, fit: d.querySelector('.viewer-pic').classList.contains('fit'),"
		+ " shown: Math.round(img.getBoundingClientRect().width), info: d.querySelector('.viewer-info').textContent }; })()",
	), (seen) => seen.open && seen.natural);
	out.desktop = desktop;
	out.pageErrors = errors.splice(0);
}

console.log(JSON.stringify(out));
ws.close();
chrome.kill("SIGTERM");
await sleep(300);
cleanup();
process.exit(0);
