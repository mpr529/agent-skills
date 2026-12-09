---
name: ts-standards-subscriptions
description: "Use this skill whenever TypeScript code in a pnpm repo (app/, packages/*, or a standalone package) subscribes to backend events through @workiva/messaging-sdk, or needs to: listening for a board-updated or user-archived event, invalidating or updating TanStack Query caches when an event arrives, making a subscription idempotent, moving existing subscription code into a subscriptions/ directory, or writing and reviewing tests for that code. Use it even when the user only says \"refresh the list when the backend says it changed\" or \"listen for events\". Do not use it for REST calls or SDK client factories (ts-standards-network), query or mutation hooks (ts-standards-hooks), components, WebSocket or SSE code that does not use @workiva/messaging-sdk, or implementing a whole ticket end to end."
metadata:
  owner: lauracallahan-wk
  backup-owner: fionamatthews-wk
  version: "1.0.0"
---

# TypeScript Messaging Subscriptions (ts-standards)

How we react to backend events in a TypeScript workspace. This is the single source of truth for every `subscriptions/` directory: code that subscribes to events through `@workiva/messaging-sdk` and keeps TanStack Query caches in step with them.

This file is the standard but may be overridden by the repo's ADRs and `AGENTS.md` rules. Existing subscription code may or may not conform. Do not copy it. Read this skill and write what it describes.

## Before you start

1. **Check the dependency.** The package you are working in must declare `@workiva/messaging-sdk` in its `package.json`. If it does not, **stop** and ask the user what to do. Do not add the dependency, and do not write a subscription against another transport instead.
2. **Find the directory.** Subscription code lives in `subscriptions/`, at package level or inside a feature folder (`ts-standards-base` — Package layout), beside `network/` and `hooks/`. If none exists where the work belongs, stop and ask the user whether to add it.
3. **Move existing subscriptions.** If subscription code already lives elsewhere (for example in `network/`, `hooks/`, or `utils/`), move it into `subscriptions/` with its test, and update its imports. Under a scoped ticket, only move files the brief names; report any others.

## Scope

Owned here: every `subscriptions/` directory and its tests — event subscriptions through `@workiva/messaging-sdk`, the cache invalidation or cache writes they trigger, and the event payload types they declare.

Not owned here: REST calls, SDK client factories, and API data shapes (`ts-standards-network`); query hooks, query-key factories, and query defaults (`ts-standards-hooks`); components (`ts-standards-react`); package structure, path ownership, and type placement (`ts-standards-base`).

## Read first

| Mode (`ts-standards-base` — How a layer skill is invoked) | Work list |
| --- | --- |
| Scoped ticket (dispatched by `scoped-ts-implementation`) | `.agents/tickets/{ticket}/brief.md` — the subscriptions work list and acceptance criteria drawn from the ticket. Required: without it, stop and report. |
| Direct use | The user's request. No brief is needed. |

Then read the package's `hooks/` query-key factories (the keys you invalidate) and any existing subscription code.

## Non-negotiables

- **Invalidate through the query-key factory**, never a re-typed literal. Import only the key factory from `hooks/`, never a hook. If the factory or key you need does not exist, stop and report it; under a scoped ticket the hooks layer is re-dispatched to add it.
- **Invalidate the narrowest key** that covers the now-stale data.
- **Prefer invalidation over `setQueryData`.** Write to the cache directly only when the event payload is the authoritative new value and a refetch would be wasteful.
- **The `QueryClient` is passed in.** A subscription receives the app's `QueryClient` from a caller or uses the query client factory; it never constructs one or imports a singleton.
- **Subscriptions are idempotent.** A second subscribe call must not create a second subscription, and every subscription can be torn down.
- **No React.** No JSX and no React hooks in `subscriptions/`. Wiring a subscription into the app's lifecycle belongs to the caller.
- **One event subscription per file**, named for the event: `subscribe-to-board-updated.ts`.

## Tests

Follow the Tests section of `ts-standards-base`. One test file beside each subscription file. Cover:

- An incoming event invalidates exactly the expected keys (spy on `queryClient.invalidateQueries`), or writes exactly the expected cache value.
- A repeated subscribe call does not subscribe twice.
- Unsubscribing stops further invalidation.

## Validation

Follow validation requirements in `ts-standards-base`.

Then verify:

- Every subscription in your work list has a file in `subscriptions/` and a matching test file.
- No subscription code remains outside `subscriptions/` in the code you touched.
- Every invalidated key comes from a query-key factory.
