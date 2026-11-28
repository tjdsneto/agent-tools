// Drives one entry page in a throwaway headless Chrome for test_bridge_browser.py.
//
//   node bridge.mjs <entry-url>
//
// Prints one JSON line after the pick checks, then waits for a line on stdin (the test posts a
// reply with a new picture meanwhile) and prints a second JSON line once the page has caught up.
// The picture puts each data-choice at a fixed spot, so a click lands by coordinates.
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";

const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const url = process.argv[2];
const profile = mkdtempSync(join(tmpdir(), "bridge-"));
const chrome = spawn(CHROME, [
	"--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
	`--user-data-dir=${profile}`, "--remote-debugging-port=0", "--window-size=1280,1400", "about:blank",
], { stdio: "ignore" });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const killer = setTimeout(() => { chrome.kill("SIGKILL"); rmSync(profile, { recursive: true, force: true }); process.exit(2); }, 50000);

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
const picked = () => evaluate(
	"(document.querySelector('form input[name=value]:checked') || {}).value || null",
);

// Clicks inside the agent's frame, at x within the picture's top band.
async function clickFrame(x) {
	const rect = await evaluate(
		"(() => { const f = document.querySelector('.frame iframe'); f.scrollIntoView({block: 'center'});"
		+ " const r = f.getBoundingClientRect(); return {x: r.left, y: r.top}; })()",
	);
	const at = { x: rect.x + x, y: rect.y + 30, button: "left", clickCount: 1 };
	await send("Input.dispatchMouseEvent", { type: "mousePressed", ...at });
	await send("Input.dispatchMouseEvent", { type: "mouseReleased", ...at });
	await sleep(300);
}

await send("Page.enable");
const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
await send("Page.navigate", { url });
await loaded;
await sleep(800);

// A half-typed answer, which neither a pick nor a new picture may drop.
await evaluate(
	"(() => { window.__samePage = true; const c = document.querySelector('input[name=comment]'); c.value = 'half typed';"
	+ " c.dispatchEvent(new Event('input', {bubbles: true})); })()",
);
// Somewhere other than the frame: the page itself, then a second frame on the page.
await evaluate("window.postMessage({inbox: 'choice', value: 'b'}, '*')");
await evaluate(
	"(() => { const f = document.createElement('iframe'); f.sandbox = 'allow-scripts';"
	+ " f.srcdoc = \"<script>parent.postMessage({inbox: 'choice', value: 'b'}, '*')<\\/script>\";"
	+ " document.body.append(f); })()",
);
await sleep(500);
const result = { fromElsewhere: await picked() };
await clickFrame(160);
result.foreignValue = await picked();
await clickFrame(310);
result.implicitOther = await picked();
await clickFrame(10);
result.matching = await picked();
result.comment = await evaluate("document.querySelector('input[name=comment]').value");
result.href = await evaluate("location.href");
console.log(JSON.stringify(result));

const src = await evaluate("document.querySelector('.frame iframe').getAttribute('src')");
await new Promise((resolve) => createInterface({ input: process.stdin }).once("line", resolve));
let after = src;
for (let i = 0; i < 50 && after === src; i++) {
	await sleep(100);
	after = await evaluate("document.querySelector('.frame iframe').getAttribute('src')");
}
await sleep(800);
// The new picture puts choice a where b was, so this click proves the new page is the one live.
await clickFrame(10);
console.log(JSON.stringify({
	srcBefore: src,
	srcAfter: after,
	picked: await picked(),
	comment: await evaluate("document.querySelector('input[name=comment]').value"),
	thread: await evaluate("(document.querySelector('.thread') || {}).textContent || ''"),
	samePage: await evaluate("window.__samePage === true"),
}));

clearTimeout(killer);
ws.close();
chrome.kill("SIGTERM");
await sleep(300);
rmSync(profile, { recursive: true, force: true });
process.exit(0);
