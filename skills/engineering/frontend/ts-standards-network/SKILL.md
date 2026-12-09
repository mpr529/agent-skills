---
name: ts-standards-network
description: "Use this skill whenever TypeScript code in a Workiva pnpm repo (app/, packages/*, or a standalone package) needs to call a backend service, or already does. That covers writing a function for a REST endpoint (GET/POST/PATCH, path params, $filter/$expand), wrapping a Workiva SDK or generated client (@workiva/iam-sdk-ts, Orval) in a client factory, and moving raw fetch, bearer tokens, or session reads out of hooks or components into network/. It also covers parsing @nextLink cursors and other response transforms, and writing or reviewing the unit tests for that code. Use it even if the user never says \"network layer\". Do not use it for useQuery or useMutation hooks, messaging-sdk event subscriptions (ts-standards-subscriptions), select logic, components, load tests, generic fetch, proxy, or CORS questions, or for implementing a whole ticket end to end."
metadata:
  owner: lauracallahan-wk
  backup-owner: fionamatthews-wk
  version: "1.0.0"
---

# TypeScript Network Layer (ts-standards)

How we talk to services from a TypeScript workspace. This is the single source of truth for every `network/` directory and for the API data shapes those functions return, wherever they live.

This file is the standard, but the repo's ADRs and `AGENTS.md` rules override it. Existing network code may or may not conform to it, so do not treat it as a source of truth and do not copy an existing transport layer. Read this skill and write what it describes.

## Scope

Owned here: every `network/` (package level, or inside a feature folder — see `ts-standards-base` — Package layout), the API data shapes they return, and the tests beside them. That includes every call to a generated client, every raw `fetch`, the types those functions return, and the transforms that produce them.

Not owned here: every `hooks/` directory, query-key factories, and the app-wide TanStack Query defaults (`ts-standards-hooks`); messaging event subscriptions (`subscriptions/`, `ts-standards-subscriptions`); components (`ts-standards-react`); package structure and path ownership (`ts-standards-base`).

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
- **No React.** No JSX. No `.tsx` under `network/` except test files. TanStack Query belongs in `hooks/`.
- **`QueryClient` is infrastructure, not data fetching.** A `QueryClient` is constructed only in a package's designated factory. Network files never construct a `QueryClient` and never call React Query hooks.
- **Session and clients resolve here.** Network files read the session from the repo's session module for raw `fetch`, or call a client factory in `network/` (see [Pattern 1](#pattern-1--client-factory)) for a generated SDK. Hooks never read session data or construct API clients.
- **One operation per file, one exported async function** (plus the transforms that operation owns — see [Transforms](#transforms)).
- **Return what the hook should consume — envelope intact.** Network functions return the full typed API response and hooks unwrap it with `select`. Map here when the raw shape is unusable by any hook (nullable coalescing, cursor parsing, wire-format conversion), and return a type placed per `ts-standards-base` — Type placement.
- **Errors propagate.** Never swallow a failure into `null`, `undefined`, or an empty list unless the ticket explicitly treats a failure as a no-op (tell the user, or the agent that invoked this skill, in one line in your report back, naming the file and why; no code comment).

## Choosing a transport

Try these in order and take the first that works. Skipping a tier is a review finding, not a preference.

1. **Generated client or SDK** — mandatory wherever one exists for the service. If a generated client or a Workiva SDK (`@workiva/iam-sdk-ts`, an Orval client under `network/**/generated/`, …) has a method for your operation, raw `fetch` is a violation. Check the package's `package.json` and existing `network/` factories, and search Sourcegraph MCP when it is reachable. If Sourcegraph is unavailable and the repo has no SDK or generated client for the service, use `fetch`.
2. **`fetch`** — only when no generated method exists. Say which transport you used when you report back.

Resolve service base URLs with `getServiceUrl('<service-name>')` from `@workiva/environment`, not a hardcoded host or a URL read from the session; it gives `wk-local` support without extra wiring. Both patterns below use `getSession()` as a stand-in for wherever the package defines its session; import from that module and use its own names.

### Pattern 1 — client factory

Wrap SDK construction in one factory per service so network files never build a client themselves.

```ts
import { IamSdk } from "@workiva/iam-sdk-ts";

const clients = new Map<string, IamSdk>();

export function getIamSdk(baseUrl: string): IamSdk {
  let iam = clients.get(baseUrl);
  if (!iam) {
    iam = new IamSdk({
      baseUrl,
      getAccessToken: async () => (await getSession()).accessToken, // the package's session accessor
    });
    clients.set(baseUrl, iam);
  }
  return iam;
}
```

Network files import the factory and call one client method each, passing `baseUrl` from `getServiceUrl('<service-name>')` (from `@workiva/environment`), never a hardcoded host or a URL read from the session:

```ts
const iam = getIamSdk(getServiceUrl("iam"));
```

Network calls may compose multiple factories when the ticket requires it.

### Pattern 2 — `fetch`
```ts
import { getServiceUrl } from "@workiva/environment";

import type { BoardListResponse } from "../board.js";

export async function fetchBoards(): Promise<BoardListResponse> {
  const { accessToken } = await getSession(); // the package's session accessor
  const endpoint = "/api/v1/boards";
  const filter = "assigneeType eq 'user' or assigneeType eq 'group'";
  const url = `${getServiceUrl("config-ui")}${endpoint}?${new URLSearchParams({ $filter: filter })}`;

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

Extract a consolidated helper when **two or more network files repeat the same fetch configuration to the same service beyond attaching authorization.** Shared auth alone is not enough.

**Extract** when the duplicated block includes things like: non-default methods, extra headers, a shared query-string builder, identical error/status branching (for example treating `409` as a domain outcome), a common JSON parse/validate step, or retry/timeout options copied verbatim.

**Do not extract** when the only overlap is hitting the same service prefix with a bearer token and a different path.

Place a warranted helper beside the service it serves in the package-level `network/` and unit test it. Network files stay one exported function each; they call the helper rather than duplicating the configuration block.

## Function signature contract

Shape every function for direct use as a TanStack Query `queryFn` or `mutationFn`.

- Default the params object (`params: GetUserListParams = {}`) when every field is optional.
- Keep the params interface private unless a hook or component needs to name it; export it when they do.
- Export the transforms an operation needs (`buildUserListFilter`, `parseNextOffset`). See [Transforms](#transforms).

## Transforms

Request builders, response mappers, cursor parsers, filter builders are all pure functions an operation needs in order to talk to its service, and every one of them lives in the network file that calls it, or in a shared network file when used across multiple operations.

- **Export them** from the network file or the shared file, so the test beside it unit-tests them directly.
- **Never in package/feature level `utils/`.** These are network concerns, not general-purpose utilities.

### Shared transforms

Keep a transform in its one network file until a **second operation needs it**. On the second consumer, move it to a shared network file and import it from both. Obey every rule the network layer does: pure, no React, no module-level state beyond cached client instances.

## Error handling

- Let failures reach the hook. TanStack Query turns a rejection into `isError`.
- `fetch` needs an explicit `if (!response.ok) throw new Error(...)`, with the status in the message.
- No retry logic, no backoff — TanStack Query owns that.

## Network tests

One test file per network file, beside it: `fetch-boards.ts` → `fetch-boards.test.ts`. Stub `fetch` with `vi.stubGlobal` and `vi.unstubAllGlobals()` in `afterEach`.

Test file hygiene:

- Call `vi.resetAllMocks()` in `afterEach` whenever the test mocks a module or uses `vi.fn()` (SDK-factory tests included). Use `vi.unstubAllGlobals()` for stubbed globals.
- Import `describe`/`it`/`expect`/`vi` from `"vitest"` only after checking the package's Vitest config for `globals: true`. If the config is not visible, omit the import and say in your reply that it depends on the `globals` setting.

Cover, per function:

- **Request shape** — `toHaveBeenCalledWith` the exact arguments. Assert on the full object, not `objectContaining`, for the primary case; this is where wrong `$expand`, `$filter`, or path-parameter bugs surface.
- **Optional parameters** — a second case proving an absent option is omitted rather than sent as `undefined`.
- **Response mapping** — the returned value, field by field, including nullable coalescing and the parsed next cursor.
- **Error propagation** — a rejecting transport (and, for `fetch`, `{ ok: false, status: 500 }`) produces a throw.
- **Transforms** — each exported builder, mapper, and parser gets its own `describe` with edge cases.


## Validation
Follow validation requirements in `ts-standards-base`.

Then verify: 
- Every service call in your work list has a network file
- Every network file has a matching test file
- Every shared transform file is imported by two or more network files.
