// Drives one entry page in a throwaway headless Chrome for test_bridge_browser.py.
//
//   node bridge.mjs <entry-url>
//
// Prints one JSON line after the pick checks, then waits for a line on stdin (the test posts a
// reply with a new picture meanwhile) and prints a second JSON line once the page has caught up.
// Chrome's DevTools connection can click inside the sandbox without changing its permissions.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { spawnThrowawayChrome } from "./throwaway-chrome.mjs";

const url = process.argv[2];
let stage = "Chrome startup";
const { chrome, profile, exited, cleanup } = spawnThrowawayChrome({ prefix: "bridge-", timeoutMs: 90000, onTimeout: () => {
	console.error(`Bridge browser timed out while waiting for ${stage}`);
} });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

let port;
for (let i = 0; i < 300 && !port; i++) {
	const file = join(profile, "DevToolsActivePort");
	if (existsSync(file)) port = readFileSync(file, "utf8").split("\n")[0].trim();
	else await sleep(100);
}
if (!port) throw new Error("Chrome did not publish its DevTools port");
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
const send = (method, params = {}, sessionId) => new Promise((resolve) => {
	const id = ++nextId;
	pending.set(id, resolve);
	ws.send(JSON.stringify({ id, method, params, sessionId }));
});
const evaluate = async (expression, sessionId, contextId) => {
	const params = { expression, returnByValue: true, awaitPromise: true, ...(contextId ? { contextId } : {}) };
	const { result, error } = await send("Runtime.evaluate", params, sessionId);
	if (error || result.exceptionDetails) {
		throw new Error(error?.message || result.result.description || result.exceptionDetails.text);
	}
	return result.result.value;
};
const picked = () => evaluate(
	"(document.querySelector('form input[name=value]:checked') || {}).value || null",
);

// The app's listener is registered first. Once this listener sees the message,
// the app has had its chance to synchronously update the radio button.
async function armChoice(source, value) {
	stage = `choice message ${value} from ${source}`;
	await evaluate(`(() => {
		const source = ${source};
		window.__choice = new Promise((resolve) => {
			function received(event) {
				if (event.source !== source || event.data?.inbox !== "choice"
					|| event.data.value !== ${JSON.stringify(value)}) return;
				window.removeEventListener("message", received);
				resolve();
			}
			window.addEventListener("message", received);
		});
	})()`);
}

const frameWindow = "document.querySelector('.frame iframe').contentWindow";

// The page ignores the first event-stream message. Wait for it before the
// fixture writes the reply that should trigger catch-up.
async function waitForEventStream() {
	stage = "initial event-stream message";
	await evaluate(`new Promise((resolve) => {
		if (open === true) resolve();
		else es.addEventListener("message", () => resolve(), { once: true });
	})`);
}

// A frame on another site runs in its own process, a target of its own. The frame origin is the
// page's host on another port, the same site, so Chrome usually keeps it in the page's process:
// then the clicks run in an isolated world of that frame, which shares its DOM, not its scripts.
async function frameContext(src) {
	const { result: { targetInfos } } = await send("Target.getTargets");
	const target = targetInfos.find(({ type, url }) => type === "iframe" && url === src);
	if (target) {
		const { result: { sessionId } } = await send("Target.attachToTarget", { targetId: target.targetId, flatten: true });
		return { sessionId, detach: () => send("Target.detachFromTarget", { sessionId }) };
	}
	const { result: { frameTree } } = await send("Page.getFrameTree");
	const frame = (frameTree.childFrames || []).map((child) => child.frame).find((f) => f.url === src);
	if (!frame) throw new Error(`No Chrome frame for ${src}`);
	const { result } = await send("Page.createIsolatedWorld", { frameId: frame.id, worldName: "bridge-test" });
	return { contextId: result.executionContextId, detach: async () => {} };
}

async function clickChoices(src, values) {
	stage = `DevTools frame for ${src}`;
	const { sessionId, contextId, detach } = await frameContext(src);
	const picks = [];
	for (const value of values) {
		await armChoice(frameWindow, value);
		const selector = `[data-choice="${value}"]`;
		await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`, sessionId, contextId);
		await evaluate("window.__choice");
		picks.push(await picked());
	}
	await detach();
	return picks;
}

await send("Page.enable");
const loaded = new Promise((resolve) => waiters.push({ method: "Page.loadEventFired", resolve }));
await send("Page.navigate", { url });
await loaded;
await waitForEventStream();

// A half-typed answer, which neither a pick nor a new picture may drop.
await evaluate(
	"(() => { window.__samePage = true; const c = document.querySelector('input[name=comment]'); c.value = 'half typed';"
	+ " c.dispatchEvent(new Event('input', {bubbles: true})); })()",
);
// Somewhere other than the frame: the page itself, then a second frame on the page.
await armChoice("window", "b");
await evaluate("window.postMessage({inbox: 'choice', value: 'b'}, '*')");
await evaluate("window.__choice");
await evaluate(`(() => {
	const f = document.createElement("iframe");
	f.id = "foreign-frame";
	f.sandbox = "allow-scripts";
	document.body.append(f);
})()`);
await armChoice("document.getElementById('foreign-frame').contentWindow", "b");
await evaluate(`document.getElementById("foreign-frame").srcdoc =
	"<script>parent.postMessage({inbox: 'choice', value: 'b'}, '*')</script>"; void 0`);
await evaluate("window.__choice");

const fromElsewhere = await picked();
const frameUrl = await evaluate("document.querySelector('.frame iframe').src");
const [foreignValue, implicitOther, matching] = await clickChoices(frameUrl, ["zzz", "other", "b"]);
const result = {
	fromElsewhere, foreignValue, implicitOther, matching,
	comment: await evaluate("document.querySelector('input[name=comment]').value"),
	href: await evaluate("location.href"),
};

const src = await evaluate(`(() => {
	const frame = document.querySelector(".frame iframe");
	const original = frame.getAttribute("src");
	window.__newPicture = new Promise((resolve) => {
		function loaded() {
			const current = frame.getAttribute("src");
			if (current === original) return;
			frame.removeEventListener("load", loaded);
			resolve(current);
		}
		frame.addEventListener("load", loaded);
	});
	return original;
})()`);
const stdin = createInterface({ input: process.stdin });
const go = new Promise((resolve) => stdin.once("line", resolve));
stage = "the test's reply";
console.log(JSON.stringify(result));
await go;
stdin.close();
stage = "new picture load";
const after = await evaluate("window.__newPicture");
// Only the replacement picture contains choice a.
const [newPick] = await clickChoices(new URL(after, url).href, ["a"]);
console.log(JSON.stringify({
	srcBefore: src,
	srcAfter: after,
	picked: newPick,
	comment: await evaluate("document.querySelector('input[name=comment]').value"),
	thread: await evaluate("(document.querySelector('.thread') || {}).textContent || ''"),
	samePage: await evaluate("window.__samePage === true"),
}));

ws.close();
chrome.kill("SIGTERM");
stage = "Chrome exit";
await exited;
cleanup();
process.exit(0);
