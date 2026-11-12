# Network mocking with Playwright

Mocks let the QA run reach states a real test user can't: other permission levels, error codes, empty and huge responses, missing fields, slow or failed requests, and feature flags in either position. Every mock is an in-browser `page.route` handler. Nothing changes on the server, and nothing outlives the page's routes.

## Installing routes

In local mode, use the Playwright MCP's `browser_run_code_unsafe`, which runs a function with the Playwright `page`. In cloud mode, make the same `page.route` calls in the Node test script. Every recipe below works in both.

```js
async (page) => {
  await page.route('**/api/v1/widgets/*', async (route) => {
    if (route.request().method() === 'OPTIONS') return route.fallback();
    await route.fulfill({
      status: 403,
      contentType: 'application/json',
      body: JSON.stringify({ message: 'Forbidden' }),
    });
  });
}
```

- **Install before the request happens.** Routes added after a page has already loaded don't affect requests it already made. Install them, then reload or navigate, or reopen the UI that makes the call.
- **Match narrowly.** Match the exact path and method the app calls. Read the app's network layer or the PR's tests to get them. A broad glob can catch unrelated requests and produce a screenshot that looks right for the wrong reason.
- **One state per screenshot.** Before setting up the next state, `page.unroute(pattern)` (or `page.unrouteAll()`) the routes from the previous one.

## Cross-origin APIs

When the app calls an API on another origin, a fulfilled response needs CORS headers, or the browser drops it:

```js
const cors = {
  'Access-Control-Allow-Origin': new URL(page.url()).origin,
  'Access-Control-Allow-Credentials': 'true',
};
await page.route('https://api.example.com/v1/things/**', async (route) => {
  const req = route.request();
  if (req.method() === 'OPTIONS') {
    return route.fulfill({
      status: 204,
      headers: {
        ...cors,
        'Access-Control-Allow-Methods': 'GET,POST,PUT,PATCH,DELETE,OPTIONS',
        'Access-Control-Allow-Headers': req.headers()['access-control-request-headers'] ?? '*',
      },
    });
  }
  await route.fulfill({ status: 200, headers: { ...cors, 'Content-Type': 'application/json' }, body: '...' });
});
```

## Capture real responses first

Before mocking a happy path, let the real request go through once and record its body:

```js
async (page) => {
  page.on('response', async (res) => {
    if (res.url().includes('/v1/things')) {
      console.log(res.status(), res.url(), await res.text().catch(() => ''));
    }
  });
}
```

Then build the mocks from the real shapes, **keeping real ids**. Apps often check that a response's ids match the page's context, such as the current org, user, or parent resource. A mock with invented ids can then fail for a reason that has nothing to do with the scenario. Keep captured bodies out of the repo and out of the QA output, since they can hold user data.

## Common scenario recipes

| Scenario | How |
|---|---|
| HTTP error | `route.fulfill({ status: 403 \| 404 \| 409 \| 429 \| 500, body })`. Use the API's real error body shape |
| Network failure | `route.abort('failed')` (or `'connectionrefused'`, `'timedout'`) |
| Loading state | Hold the response: `await new Promise(r => setTimeout(r, 15000)); await route.fulfill(...)`, and screenshot while it's held |
| Empty / huge list | Fulfill with `[]`, or with many items generated from one real item |
| Missing or blank field | Take a real body, then delete the field or set it to `''`, `null`, or whitespace |
| Modify a real response | `const res = await route.fetch(); const json = await res.json(); json.x = ...; await route.fulfill({ response: res, json })` |
| Polling / async operation | Keep a counter in the handler and return `queued` → `running` → `completed` across calls |
| Time-based UI | `page.clock.install({ time })` / `page.clock.fastForward(ms)`, or mock the timestamps in the response |
| Feature flag off/on | Find the flag SDK's evaluation request in the network log (e.g. a LaunchDarkly `sdk/evalx` call), and fulfill it with the real payload with that one flag flipped. Clear any cached flag values (localStorage) and reload. URL or extension overrides aren't reliable |
| Request body assertions | In the handler, read `route.request().postDataJSON()` and record it, then assert on it before the screenshot |

## Verify before trusting a screenshot

Check `browser_network_requests`, or keep a hit counter in each handler that you return from a later `browser_run_code_unsafe`, and confirm:

- every mock for this state was hit
- requests the scenario says must *not* happen (e.g. "no lookup when forbidden", "nothing sent on confirm") have zero hits

A screenshot of the right UI with an unhit mock is not evidence of anything.

## Browser quirks

- **Clicks or rendering stall in a background tab.** The tab may be `visibilityState: hidden`. Run this over CDP:
  ```js
  async (page) => {
    const s = await page.context().newCDPSession(page);
    await s.send('Emulation.setFocusEmulationEnabled', { enabled: true });
  }
  ```
- **Accessible names.** Check them with `page.getByRole(role, { name })`. Don't read them off a snapshot.
- **Tooltips and hovers.** Hover with `browser_hover` and wait for the tooltip text, then take the screenshot.

## Cleanup

At the end, and between states: `page.unrouteAll({ behavior: 'ignoreErrors' })`, restore the clock, and clear any storage you seeded. Finish with a reload so the user's tab is back to real data.
