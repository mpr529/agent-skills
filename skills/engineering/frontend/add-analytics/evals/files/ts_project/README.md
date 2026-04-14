# Analytics Browser Example

This is a small browser application that demonstrates how to use the browser analytics SDK from `@workiva/analytics`.

## Features

- Registers the browser analytics provider
- Tracks sample page, CTA, and checkout events
- Shows an in-page event log for quick verification
- Falls back to `TestProvider` on `localhost` so the example is still useful during local development

## Prerequisites

Before running the example, make sure the main TypeScript package dependencies are installed:

```bash
cd ../..
pnpm install
```

## Setup

Install the example dependencies from `ts/`:

```bash
pnpm example:browser:install
```

Or install directly inside this example:

```bash
cd example/browser
pnpm install
```

## Running the Example

Start the Vite dev server:

```bash
pnpm example:browser:dev
```

Then open the local URL printed by Vite in your browser.

## Localhost Behavior

The production browser provider intentionally does not register on `localhost`. To keep the example usable in local development, this demo automatically uses `TestProvider` when served from `localhost`.

That means:

- your `analytics.track(...)` calls still work
- events are displayed in the on-page log
- no Amplitude events are sent while running locally

If you want to force the real browser provider for a non-local environment, run the example somewhere other than `localhost`.

## Example Flow

The app will:

1. Register a provider
2. Immediately track `browser_example_loaded`
3. Let you trigger additional events with the UI buttons
4. Show the event payloads in the event log

## Key Files

- `index.html` bootstraps the browser example
- `src/main.ts` wires up the provider and demo UI

## Next Steps

To adapt this into a real browser app:

1. Replace the demo buttons with your application events
2. Keep using `analytics.track(...)` from shared app code
3. Register `AmplitudeESMProvider` during application startup in supported environments
