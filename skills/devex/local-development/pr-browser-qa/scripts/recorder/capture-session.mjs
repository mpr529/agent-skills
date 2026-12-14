#!/usr/bin/env node
// Saves the signed-in state of the user's debug browser, so a separate recording browser can
// start signed in. It attaches over CDP, reads the app tab's cookies, localStorage, and
// sessionStorage, writes them to a file only the user can read, and disconnects. It never
// navigates, reloads, or closes anything in the user's browser.
//
// Usage: node capture-session.mjs --app <app url prefix> --out <session.json>
//                                 [--cdp http://127.0.0.1:9222] [--indexeddb]
import { chromium } from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';

const args = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : fallback;
};
const app = opt('app');
const out = opt('out');
const cdp = opt('cdp', `http://127.0.0.1:${process.env.PR_BROWSER_QA_CDP_PORT || 9222}`);
const indexedDB = args.includes('--indexeddb');

if (!app || !out) {
  console.error('Usage: node capture-session.mjs --app <app url prefix> --out <session.json> [--cdp <url>] [--indexeddb]');
  process.exit(2);
}

const browser = await chromium.connectOverCDP(cdp);
const pages = browser.contexts().flatMap((c) => c.pages());
const page = pages.find((p) => p.url().startsWith(app));
if (!page) {
  console.error(`No tab's URL starts with ${app}. Open tabs:\n${pages.map((p) => `  ${p.url()}`).join('\n')}`);
  process.exit(1);
}

const storageState = await page.context().storageState({ indexedDB });
const tab = await page.evaluate(() => ({
  origin: location.origin,
  url: location.href,
  userAgent: navigator.userAgent,
  items: Object.fromEntries(Object.keys(sessionStorage).map((k) => [k, sessionStorage.getItem(k)])),
  localStorage: Object.keys(localStorage).map((name) => ({ name, value: localStorage.getItem(name) })),
}));
// Over CDP, storageState() only lists localStorage for origins Playwright saw load itself, which
// misses a tab that was open before it attached. Take the tab's own localStorage instead.
const own = storageState.origins.find((o) => o.origin === tab.origin);
if (own) own.localStorage = tab.localStorage;
else storageState.origins.push({ origin: tab.origin, localStorage: tab.localStorage });
delete tab.localStorage;
delete tab.items.__pr_browser_qa_overlay_state;
delete tab.items.__pr_browser_qa_restored;

await fs.mkdir(path.dirname(path.resolve(out)), { recursive: true });
await fs.writeFile(
  out,
  JSON.stringify({
    capturedAt: new Date().toISOString(),
    url: tab.url,
    userAgent: tab.userAgent,
    storageState,
    sessionStorage: { origin: tab.origin, items: tab.items },
  }),
  { mode: 0o600 },
);

// Counts only: the values are live session tokens.
console.log(
  `Saved ${out}: ${storageState.cookies.length} cookies, ${storageState.origins.length} localStorage origins, ` +
    `${Object.keys(tab.items).length} sessionStorage keys, from ${tab.url}`,
);
// Exit without browser.close(): dropping the CDP connection leaves the user's browser and tabs as they are.
process.exit(0);
