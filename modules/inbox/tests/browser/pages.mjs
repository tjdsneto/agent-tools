// One headless Chrome for the tests of the React pages (../react_page.py). It stays up while they run.
//
// Each line on stdin asks for one thing, each line on stdout is what came of it:
//   {"open": {"url", "width", "height", "scheme", "touch", "init", "block"}}  a page of its own, with nothing kept from another
//       (in it, window.listening ends once the page hears of changes; block: addresses that do not load)
//   {"run": "<the body of an async function of (page, args)>", "args"}  in Node, with Playwright's page
//   {"close": true}  what the page logged as an error, and how far it scrolls sideways
import { createRequire } from "node:module";
import { createInterface } from "node:readline";
import { WAIT_LIMIT_MS } from "./throwaway-chrome.mjs";

const { chromium } = createRequire(new URL("../../web/package.json", import.meta.url))("playwright");
const browser = await chromium.launch({ executablePath: process.env.CHROME });
// Shorter while writing a test: WAIT_MS=3000.
const patience = Number(process.env.WAIT_MS) || WAIT_LIMIT_MS;
let context, page, errors;

// Runs before the page's own script. The first message of the stream only says that it is up.
function hear() {
	window.EventSource = class extends EventSource {
		constructor(...how) {
			super(...how);
			window.listening = new Promise((resolve) => this.addEventListener("message", () => resolve(true), { once: true }));
		}
	};
}

const acts = {
	async open({ url, width, height, scheme, touch, init, block }) {
		await context?.close();
		context = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, hasTouch: touch, isMobile: touch });
		context.setDefaultTimeout(patience);
		errors = [];
		page = await context.newPage();
		page.on("pageerror", (error) => errors.push(String(error)));
		page.on("console", (message) => message.type() === "error" && errors.push(message.text()));
		await page.addInitScript(hear);
		if (init) await page.addInitScript(init);
		if (block) await page.route(block, (route) => route.abort());
		await page.goto(url);
	},
	run: (body, args) => new (async () => {}).constructor("page", "args", body)(page, args),
	async close() {
		const sideways = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
		await context.close();
		context = undefined;
		return { errors, sideways };
	},
};

for await (const line of createInterface({ input: process.stdin })) {
	const { args, ...asked } = JSON.parse(line);
	const [[act, what]] = Object.entries(asked);
	try {
		console.log(JSON.stringify({ gave: (await acts[act](what, args)) ?? null }));
	} catch (error) {
		console.log(JSON.stringify({ failed: String(error.stack ?? error) }));
	}
}
await browser.close();
