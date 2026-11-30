// Loads the feed at phone widths and measures the view tabs.
//
//   node tabs.mjs <feed-url> <width> [<width> ...]
//
// Prints one JSON line keyed by width: { strip: {left, right, fadeStart, scrollWidth, clientWidth},
// tabs: [{label, top, bottom, left, right, hitAbove, hitBelow}] }.
// hitAbove and hitBelow say whether a tap 3px outside the pill's top and bottom edge
// still lands on that tab's link, which together make the 36px pill a 42px+ target.
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const [url, ...rest] = process.argv.slice(2);
const widths = (rest.length ? rest : ["375"]).map(Number);
const profile = mkdtempSync(join(tmpdir(), "tabs-"));
const chrome = spawn(CHROME, [
	"--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
	`--user-data-dir=${profile}`, "--remote-debugging-port=0", "--window-size=1280,1400", "about:blank",
], { stdio: "ignore" });
const exited = new Promise((resolve) => chrome.on("exit", resolve));
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const cleanup = () => rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
const killer = setTimeout(() => { chrome.kill("SIGKILL"); process.exit(2); }, 60000);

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
	const strip = document.querySelector("nav.tabs");
	const s = strip.getBoundingClientRect();
	const fade = parseFloat(getComputedStyle(strip).maskImage.match(/(\\d+(?:\\.\\d+)?)px/)?.[1] || "0");
	const hit = (a, x, y) => document.elementFromPoint(x, y)?.closest("a") === a;
	const tabs = [...strip.querySelectorAll("a")].map((a) => {
		const r = a.getBoundingClientRect();
		const x = (r.left + r.right) / 2;
		return {
			label: a.innerText.trim(), top: r.top, bottom: r.bottom, left: r.left, right: r.right,
			hitAbove: hit(a, x, r.top - 3), hitBelow: hit(a, x, r.bottom + 3),
		};
	});
	return {
		strip: { left: s.left, right: s.right, fadeStart: s.right - fade, scrollWidth: strip.scrollWidth, clientWidth: strip.clientWidth },
		tabs,
	};
})()`;

await send("Page.enable");
const results = {};
for (const width of widths) {
	await send("Emulation.setDeviceMetricsOverride", { width, height: 800, deviceScaleFactor: 2, mobile: true });
	const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
	await send("Page.navigate", { url });
	await loaded;
	await sleep(200);
	results[width] = await evaluate(MEASURE);
}
console.log(JSON.stringify(results));

clearTimeout(killer);
ws.close();
chrome.kill("SIGTERM");
await exited;
try { cleanup(); } catch {}
process.exit(0);
