// Drives one entry page and checks the agent frame grows to its content height.
//
//   node height.mjs <entry-url>
//
// Prints one JSON line: { iframeHeight }.
import { spawnThrowawayChrome, until } from "./throwaway-chrome.mjs";

const url = process.argv[2];
const { chrome, debuggingPort, cleanup } = spawnThrowawayChrome({ prefix: "height-" });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const port = await debuggingPort();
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

const iframeHeight = await until(() => evaluate(
	"(() => { const f = document.querySelector('.frame iframe'); return f ? Math.round(f.getBoundingClientRect().height) : 0; })()",
), (seen) => seen >= 500);

console.log(JSON.stringify({ iframeHeight }));

ws.close();
chrome.kill("SIGTERM");
await sleep(300);
cleanup();
process.exit(0);
