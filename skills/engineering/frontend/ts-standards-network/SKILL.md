---
name: ts-standards-network
description: Definitive standards for the TypeScript network and service layer in TypeScript pnpm workspaces (an `app/` plus `packages/*`) — every `network/` directory and the API types it declares under app/src/ and packages/*/src/ — generated API clients, raw fetch calls, domain types, request builders and response converters, and network tests. Use when writing, reviewing, or fixing the data-transport layer, on its own or as a layer of a scoped ticket.
metadata:
  owner: lauracallahan-wk
  backup-owner: fionamatthews-wk
  version: "1.0.0"
---

# TypeScript Network Layer (ts-standards)

How we talk to services from a TypeScript workspace. This is the single source of truth for every `network/` directory and for the API data shapes those functions return, wherever they live.

This file is the standard. Existing network code may or may not conform to it, so do not treat it as a source of truth and do not copy an existing transport layer. Read this skill and write what it describes.

## Scope

Owned here: every `network/` directory in `app/src/` and every `packages/*/src/` (package level, or inside a feature folder — see `ts-standards-base` — Package layout), the API data shapes they return (in `network/` or a shared type module such as `src/board.ts` — see `ts-standards-base` — Type placement), and the tests beside them. That includes every call to a generated client, every raw `fetch`, the domain types those functions return, and the transforms that produce them.

Not owned here: every `hooks/` directory, query-key factories, and the app-wide TanStack Query defaults (`query-config.ts`, `ts-standards-hooks`); components (`ts-standards-react`); package structure and path ownership (`ts-standards-base`).

## Read first

Your **work list** is your completeness checklist:

| Mode (`ts-standards-base` — How a layer skill is invoked) | Work list |
| --- | --- |
| Scoped ticket (dispatched by `scoped-ts-implementation`) | `.agents/tickets/{ticket}/brief.md` — the network work list and acceptance criteria drawn from the ticket. Required: without it, stop and report. The brief is the whole scope. |
| Direct use | The user's request. No brief is needed. |

Then read the existing `network/` and type modules of the package you are working in to see what already exists, and work inward from the service: pick the transport, then write the network function.

## Non-negotiables

- **Every service call in your work list gets a network file.** The hooks layer is forbidden from inlining transport, so a missing file blocks it. If you cannot implement one, stop and report it rather than leaving the hook to improvise. A hook never inlines the call: under a scoped ticket the hooks layer reports the missing file and this layer is re-dispatched to write it; in direct use the missing file is written here, to this skill.
- **Work outside your work list is not yours.** If the gap is adjacent work not on the brief or the user's request, stop and report it rather than expanding scope.
- **No React.** No `useQuery`, `useMutation`, `useState`, `useEffect`, or any import from `"react"`. No JSX. No `.tsx` under `network/` except test files. TanStack Query belongs in `hooks/`; the network layer is plain async functions.
- **`QueryClient` is infrastructure, not data fetching.** A `QueryClient` is constructed only in a package's designated factory (for example `network/make-query-client.ts`). Other network files may import the `QueryClient` **type** and accept a `QueryClient` argument when invalidating cache. Operation files never construct a `QueryClient` and never call React Query hooks.
- **Session and clients resolve here.** Operation files call `getSession()` from the workspace's session package for raw `fetch`, or a client factory in the package's `network/` (see [Pattern 1](#pattern-1--client-factory)) for a generated SDK. Hooks never fetch session data or construct API clients.
- **One operation per file, one exported async function** (plus the transforms that operation owns — see [Transforms](#transforms)).
- **No mutable test overrides.** No `let xxxOverride`, no `setXxxForTesting()`. Module-level state is limited to the cached instances a client or `QueryClient` factory holds.
- **Return what the hook should consume — envelope intact.** Network functions return the full typed API response and hooks unwrap it with `select`. Map here when the raw shape is unusable by any hook (nullable coalescing, cursor parsing, wire-format conversion), and return a type declared in the package's type module.
- **Type modules declare, they do not compute.** Every export there is an `export interface` or an `export type`. A type module that contains a `return` statement is in the wrong place — the transform belongs in the network file that calls it.
- **Errors propagate.** Never swallow a failure into `null`, `undefined`, or an empty list unless the ticket explicitly treats a failure as a no-op (document why in one line).
- **Every network file has a test beside it and at least one consuming hook.** `knip` fails on an unimported network file.

## Directory layout and naming

```
packages/{name}/src/
  network/
    fetch-boards.ts                ← one operation per file
    fetch-boards.test.ts
    make-query-client.ts           ← infrastructure
    messaging-sdk/                 ← subscriptions
  board.ts                    ← domain types — declarations only
  types.ts
app/src/network/
  iam-sdk.ts                  ← client factory
  get-organization.ts
  get-organization.test.ts
```

Network files are named for the **operation**, verb first (`fetch-boards.ts`, `get-organization.ts`) — not for the resource. The exported function is the camelCase form of the filename: `get-organization.ts` exports `getOrganization`.

Operation files start in the feature folder's `network/` and move up to the package-level `network/` only when more than one feature uses them (see `ts-standards-base` — Package layout).

## Choosing a transport

Try these in order and take the first that works. Skipping a tier is a review finding, not a preference.

1. **Generated client or SDK** — mandatory wherever one exists for the service. If a generated client or a Workiva SDK (`@workiva/iam-sdk-ts`, `@workiva/messaging-sdk`, an Orval client under `network/**/generated/`, …) has a method for your operation, raw `fetch` is a violation. Check the package's `package.json` and existing `network/` factories before concluding none exists.
2. **`fetch`** — only when no generated method exists. Say which transport you used when you report back.

### Pattern 1 — client factory

Wrap SDK construction in one factory per service so operation files never build a client themselves. The factory resolves the token from the session lazily, so a refreshed token is used:

`app/src/network/iam-sdk.ts`

```ts
import { getSession } from "@scope/session";
import { IamSdk } from "@workiva/iam-sdk-ts";

const clients = new Map<string, IamSdk>();

export function getIamSdk(baseUrl: string): IamSdk {
  let iam = clients.get(baseUrl);
  if (!iam) {
    iam = new IamSdk({
      baseUrl,
      getAccessToken: async () => (await getSession()).accessToken,
    });
    clients.set(baseUrl, iam);
  }
  return iam;
}
```

Operation files import the factory and call one client method each. Operations may compose multiple factories when the ticket requires it. Import factories and shared helpers — not other operation files.

### Pattern 2 — `fetch`

`packages/{name}/src/network/fetch-boards.ts`

```ts
import { getSession } from "@scope/session";

import type { BoardListResponse } from "../board.js";

export async function fetchBoards(): Promise<BoardListResponse> {
  const { accessToken, baseUrl } = await getSession();
  const endpoint = "/api/v1/boards";
  const filter = "assigneeType eq 'user' or assigneeType eq 'group'";
  const url = `${baseUrl}${endpoint}?${new URLSearchParams({ $filter: filter })}`;

  const response = await fetch(url, {
    headers: { authorization: `Bearer ${accessToken}` },
  });

  if (!response.ok) {
    throw new Error(`Fetching boards failed (status: ${response.status})`);
  }

  return (await response.json()) as BoardListResponse;
}
```

`fetch` does not reject on 4xx/5xx. Checking `response.ok` and throwing is mandatory — omit it and the hook reports success on a 500. Hold the service path in a constant when it is reused or non-obvious. Build query strings with `URLSearchParams` rather than string concatenation.

When an API returns a paged envelope with `@nextLink`, either loop until exhausted and accumulate results, or return a typed next cursor the hook can hand to `getNextPageParam`. Most calls are a single request like the example above.

#### Shared `fetch` helpers (when to extract)

Extract a consolidated helper when **two or more operation files repeat the same fetch configuration to the same service beyond attaching authorization.** Shared auth alone is not enough — `getSession()` already centralizes token and base URL.

**Extract** when the duplicated block includes things like: non-default methods, extra headers, a shared query-string builder, identical error/status branching (for example treating `409` as a domain outcome), a common JSON parse/validate step, or retry/timeout options copied verbatim.

**Do not extract** when the only overlap is hitting the same service prefix with a bearer token and a different path — keep each operation inline.

Place a warranted helper beside the service it serves in the package-level `network/` (for example `network/boards-service/fetch-boards-service.ts`) and unit-test it. Operation files stay one exported function each; they call the helper rather than duplicating the configuration block.

## Function signature contract

Shape every function for direct use as a TanStack Query `queryFn` or `mutationFn`:

```ts
export async function verbNoun(
  params: VerbNounParams,
): Promise<ReturnType>;
```

- Default the params object (`params: GetUserListParams = {}`) when every field is optional.
- Keep the params interface private unless a hook or component needs to name it; export it when they do.
- Export the transforms an operation needs (`buildUserListFilter`, `parseNextOffset`) from the same file so they can be unit-tested directly. They stay in the network file; they do not move to `utils/` or a type module. See [Transforms](#transforms).

## Domain types

Request params, response DTOs, and enums that hooks and network code consume are network-owned wherever they live. Place them per `ts-standards-base` — Type placement: start in the `network/` file that needs them, then move to `network/types.ts` or a shared module (`types.ts`, `types/`, or a domain module such as `board.ts`) when other files need them. Shared type modules hold declarations and nothing else.

- Plain `type` / `interface` declarations. No classes, no runtime validation library.
- Generated client types may be imported by type modules and `network/` only. A hook or component importing from a generated client means a transform or a re-exported type is missing.
- A type that only one operation names and nothing else will ever import may stay private in that operation file. Otherwise move it per Type placement.
- Prefer a generated `*ApiInterface` type over the concrete `*Api` class wherever you name a client in a type position — a test mock then satisfies the type without an `as unknown as` cast.
- Re-export a type from the package barrel when a consumer outside the package needs it, and whenever it appears in a public signature (`ts-standards-base` — Exports).

## Transforms

Request builders, response mappers, cursor parsers, filter builders: **one category, not several.** They are all pure functions an operation needs in order to talk to its service, and every one of them lives in the network file that calls it, or in a shared network file when used across multiple operations.

- **Export them** from the network file or the shared file, so the test beside it unit-tests them directly.
- **Never in a type module.** Type modules hold no code. A transform there is a review finding.
- **Never in `utils/`.** These are transport concerns, not general-purpose utilities.

### Shared transforms

Keep a transform in its one network file until a **second operation genuinely needs it**. On the second consumer, move it to a shared network file and import it from both. Obey every rule the network layer does: pure, no React, no module-level state beyond cached client instances.

Do not import one **operation** file from another — that couples unrelated reads and writes. Shared transforms and client factories are the extraction points.

### Anti-pattern: module-level test overrides

Never add `setXxxForTesting()` / `resetXxxForTesting()` anywhere in this layer. It bypasses the module boundary and leaks global state between tests. Mock the module with `vi.mock` instead.

## Error handling

- Let failures reach the hook. TanStack Query turns a rejection into `isError`; a swallowed error becomes a silently empty screen.
- `fetch` needs an explicit `if (!response.ok) throw new Error(...)`, with the status in the message.
- Throw `Error` with a message naming the operation and status (`Fetching boards failed (status: 500)`). No custom error classes unless a component needs to branch on the type.
- Never surface server error text to the user; components show generic copy (`ts-standards-react` — Rendering hook state).
- No retry logic, no backoff — TanStack Query owns that.

## Messaging subscriptions and invalidation

Some packages subscribe to backend events through `@workiva/messaging-sdk` (for example `network/messaging-sdk/subscriptions.ts`) and invalidate React Query caches when an event arrives. That wiring is owned by this layer.

- Invalidate the narrowest key that covers the now-stale data.
- Always invalidate through the query-key factory (`hooks/{resource}-query-keys.ts`, `ts-standards-hooks` — Directory layout and naming), never a re-typed literal. Import only the key factory from `hooks/`, never a hook. A typo'd key fails silently — the UI just shows stale data.
- Prefer invalidation over `setQueryData`. Write to the cache directly only when the event payload is the authoritative new value and a refetch would be wasteful.
- Resolve the `QueryClient` inside the handler, not at subscription time, so the reference stays fresh if the provider tree remounts.
- Subscriptions are idempotent: a second call must not create a second subscription.

## Network tests

One test file per network file, beside it: `fetch-boards.ts` → `fetch-boards.test.ts`. Mock the session package and use the package's session fixture (e.g. `test/session.ts`); stub `fetch` with `vi.stubGlobal` and `vi.unstubAllGlobals()` in `afterEach`.

Cover, per function:

- **Request shape** — `toHaveBeenCalledWith` the exact arguments. Assert on the full object, not `objectContaining`, for the primary case; this is where wrong `$expand`, `$filter`, or path-parameter bugs surface.
- **Optional parameters** — a second case proving an absent option is omitted rather than sent as `undefined`.
- **Response mapping** — the returned value, field by field, including nullable coalescing and the parsed next cursor.
- **Error propagation** — a rejecting transport (and, for `fetch`, `{ ok: false, status: 500 }`) produces a throw.
- **Transforms** — each exported builder, mapper, and parser gets its own `describe` with edge cases.
- **Subscriptions** — an incoming event invalidates exactly the expected keys, and a repeated subscribe call does not subscribe twice.

No snapshot tests, no skipped or `todo` tests, no test over 3 seconds.

## Validation

From the repo root:

```
pnpm typecheck
pnpm --filter <pkg> test:unit
pnpm lint
pnpm depcheck
pnpm format
```

Then confirm, for each `network/` directory you touched:

```
rg -n 'useQuery|useMutation|useState|useEffect|from "react"' <pkg>/src --glob '**/network/**'   # zero results
rg -n 'ForTesting' <pkg>/src --glob '**/network/**'                                             # zero results
rg -n ': any|as any' <pkg>/src --glob '**/network/**'                                           # zero results
find <pkg>/src -path '*/network/*' -name '*.tsx' ! -name '*.test.tsx'                          # zero results

rg -l 'fetch\(' <pkg>/src --glob '**/network/**'          # every file listed here
rg -l 'response\.ok' <pkg>/src --glob '**/network/**'     #   must also appear here
```

Finally, reconcile by hand: every service call in your work list has a network file, every network file has a matching test file, every operation file is imported by at least one hook, every shared transform file is imported by two or more operation files.
