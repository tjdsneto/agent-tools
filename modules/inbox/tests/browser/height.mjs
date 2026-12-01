// Drives one entry page and checks the agent frame grows to its content height.
//
//   node height.mjs <entry-url>
//
// Prints one JSON line: { iframeHeight }.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const url = process.argv[2];
const { chrome, profile, cleanup } = spawnThrowawayChrome({ prefix: "height-", timeoutMs: 30000 });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

let port;
for (let i = 0; i < 100 && !port; i++) {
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

await send("Page.enable");
const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
await send("Page.navigate", { url });
await loaded;

let iframeHeight = 0;
for (let i = 0; i < 50; i++) {
	await sleep(100);
	iframeHeight = await evaluate(
		"(() => { const f = document.querySelector('.frame iframe'); return f ? Math.round(f.getBoundingClientRect().height) : 0; })()",
	);
	if (iframeHeight >= 500) break;
}

console.log(JSON.stringify({ iframeHeight }));

ws.close();
chrome.kill("SIGTERM");
await sleep(300);
cleanup();
process.exit(0);
