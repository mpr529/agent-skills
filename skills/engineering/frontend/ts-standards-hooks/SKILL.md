---
name: ts-standards-hooks
description: "Use this skill before writing, changing, reviewing, or testing any React Query (TanStack Query) hook in our TypeScript repos. It holds the house rules that override general React Query knowledge. Load it even when the task looks routine: a new query, paginated, infinite, or mutation hook; a delete or update mutation that invalidates or refetches a list; useQuery vs useInfiniteQuery and getNextPageParam; query keys; whether staleTime or refetch options belong in the hook or in shared defaults; what a hook should return; or hook test files (success, error, network-call arguments). Applies to anything named use*Query or use*Mutation, or kept in a hooks/ folder of an app or package. Skip it for network/API functions, components and dialogs, UI-only hooks with no server data, devtools setup, and other data libraries."
metadata:
  owner: lauracallahan-wk
  backup-owner: fionamatthews-wk
  version: "1.0.0"
---

# TypeScript React Hooks (ts-standards)

How we write the data-access layer in a TypeScript workspace. This is the single source of truth for every `hooks/` directory.

This file is the standard. Existing hooks may or may not conform. Do not copy an existing hooks layer. Read this skill and write what it describes.

Use TanStack Query v5.

## Scope

Owned here: every `hooks/` directory (package level, or inside a feature folder — see `ts-standards-base` — Package layout) — TanStack Query data hooks, query-key factories (`*-query-keys.ts`), cache invalidation helpers (`invalidate-*`), and hook tests — plus the query defaults in `query-config.ts` files.

Not owned here: `network/` (`ts-standards-network`) — including messaging subscriptions that invalidate the cache when a backend event arrives; components, component tests, and UI-only hooks that touch no query cache (`ts-standards-react`, in `components/`); package structure, path ownership, and type placement (`ts-standards-base`).

## Read first

| Mode (`ts-standards-base` — How a layer skill is invoked) | Work list |
| --- | --- |
| Scoped ticket (dispatched by `scoped-ts-implementation`) | `.agents/tickets/{ticket}/brief.md` — the hooks work list and acceptance criteria drawn from the ticket. Required: without it, stop and report. |
| Direct use | The user's request. No brief is needed. |

Then read:

- The package's `network/` — the functions you wrap; these are your only transport
- The package's shared type modules — existing domain types (see `ts-standards-base` — Type placement)
- The package's query defaults (its `query-config.ts` and `QueryClient` factory)

Work outward from the network layer: one data hook per network function.

## Non-negotiables

- **Hooks never perform transport.** No `fetch(`, no `new XxxApi(`, no API-client method call inside a hook file. Every `queryFn` and `mutationFn` delegates to a function in a `network/` directory. If the network function does not exist, never inline the call to unblock yourself. Under a scoped ticket, **stop and report it as missing** — the network layer is sent back to write it. In direct use, follow the `ts-standards-network` skill and write it in `network/` when the request covers it; otherwise report it. This covers the transforms the call needs as much as the call itself: a `build*Request`, `map*`, or filter-builder function belongs in the network file it feeds, never in a hook file.
- **One hook per network function.** Reads → `useQuery` (or `useInfiniteQuery` for paginated lists). Writes → `useMutation`.
- **Dependencies resolve inside `queryFn` / `mutationFn`.** Session data is read by the network function.
- **No `useEffect` in a data hook.** Data fetching is TanStack Query's job. `useEffect` is permitted only in a UI-only hook, which lives in `components/` (`ts-standards-react`).
- **No JSX.** Hook files are `.ts`, never `.tsx`.
- **Unwrap with `select`.** The network function returns the response and `select` returns the data subset the component consumes (`select: (response) => response.data`). `select` narrows; it does not convert into a new object type — that is the network layer's responsibility.
- **Return the entire TanStack result object.** Components need the whole state machine (`isPending`, `isError`, `error`, `data`). Do not reshape it into a bespoke `{ items, loading }` object.
- **Every hook is exported, consumed, and tested.** `knip` fails on an unused hook.

## Directory layout and naming

```
hooks/
  use-boards-query.ts           ← one hook per file, named for the hook
  use-boards-query.test.ts
  use-delete-board-mutation.ts
  boards-query-keys.ts          ← query-key factory for the resource
```

Kebab-case filenames matching the hook: `use-{noun}-query.ts` for reads, `use-{verb-noun}-mutation.ts` for writes. The query-key factory for a resource lives in its own `{resource}-query-keys.ts` file in `hooks/`.

UI-only hooks holding local state (debounce, selection, confirmation) touch no server data and no query cache, so they live in `components/` and follow `ts-standards-react` (`ts-standards-base` — Path ownership).

## Data hooks

A hook for a generated client should not need to fetch session data; the network function handles that.

For both read and write hooks, you do not need to `await` within the `mutationFn` or `queryFn` — return the network function's promise and TanStack handles it.

Queries are already cached by `staleTime`. Do not add a caching layer — no accessor hook that memoizes the client in a query, no module-level singleton, no `useMemo` over the factory.

Variables beyond a single primitive get a named type so the call site is typed at the component boundary.

Reference shape (`hooks/use-boards-query.ts`):

```ts
import { useQuery, type UseQueryResult } from "@tanstack/react-query";

import type { BoardWithAssignments, BoardListResponse } from "../board.js";
import { fetchBoards } from "../network/fetch-boards.js";
import { boardsQueryKeys } from "./boards-query-keys.js";

export function useBoardsQuery(): UseQueryResult<BoardWithAssignments[], Error> {
  return useQuery<BoardListResponse, Error, BoardWithAssignments[]>({
    queryFn: fetchBoards,
    queryKey: boardsQueryKeys.all,
    select: (response) => response.data,
  });
}
```

## Query keys

- **Derive one key per distinct response shape.** Two hooks may share a key only when they share a `queryFn` and differ solely by `select` — that is how specialized hooks reuse the cache.
- **Do not add session values to keys.** Never put workspace, user, or other session values in a key.
- **Every scoping and shaping parameter the `queryFn` passes to the network function is in the key.** A filter, search term, or id that changes the response but is missing from the key serves stale data for the wrong input.
- Keys hold serializable values — primitives and plain objects. No functions, class instances, or `Date` objects.
- Export the key when another file invalidates against it or a test asserts on it; keep it module-private otherwise.

## Query options

The `QueryClient` sets `defaultStaleTime` via `defaultOptions`, so most hooks omit `staleTime`. Read the package's `QueryClient` configuration before writing hooks so you know what you are inheriting.

Override a default when a query's data has a different shelf life or failure profile than the repo's typical query. Always use a named constant defined in `QueryClient` config file rather than a literal.

What to avoid is the **reflexive** override: copying `staleTime` and `refetchOnWindowFocus` into every hook restates the default in a dozen places and makes the real per-resource decisions invisible. If an option ends up on every hook in the feature, it belongs in config file instead.

## Pagination

Offset-paginated lists use `useInfiniteQuery` with the network function returning its own next cursor.

The page offset stays out of the key — `useInfiniteQuery` holds every page under one entry and tracks the cursor through `pageParam`. A resource is paginated one way or the other: do not also ship a `useQuery` over the same key, or the two write incompatible shapes to one cache entry.

Parsing the next offset out of a `@nextLink` or envelope is the network layer's job — the hook consumes an already-typed `nextOffset`.

## Mutations and cache invalidation

- **Invalidate in `onSuccess`** through the key factory or a shared invalidation helper, never a re-typed literal. Invalidate the narrowest key that covers the now-stale data.
- **Do not double-invalidate.** When a messaging subscription (`ts-standards-network`) already invalidates the same keys on the backend event for this write, do not also invalidate in `onSuccess` unless the user's own change must be reflected before the event arrives — and then say so in one line.
- Prefer invalidation over `setQueryData`. Write to the cache directly only when the mutation response is the authoritative new value and a refetch would be wasteful, or for an optimistic update with an `onError` rollback.
- **Log failures in `onError`** with the package or area logger (`ts-standards-base` — Logging). User-facing error copy belongs to the component, not the hook.
- `useQueryClient()` is the only way a hook reaches the cache; never import a `QueryClient` singleton into a hook.

### What the hook does not own

Pending state, confirmation dialogs, and form-level error copy belong to components.

## Hook tests

Hook tests are additive. They do not replace the component tests required by the `ts-standards-react` skill — components still have to prove they render each state.

Cover, per hook:

- **Success** — `await waitFor(() => expect(result.current.isSuccess).toBe(true))`, then assert the shape the component consumes (post-`select`).
- **Arguments** — the mock was called with exactly the parameters the hook was supposed to translate (filters, offsets, expands). This is where key-to-parameter bugs surface.
- **Error** — a rejecting mock produces `isError`, and the error is propagated rather than swallowed.
- **Pagination** — `fetchNextPage()` requests the next offset and accumulates pages.
- **Mutations** — `onSuccess` invalidates exactly the expected keys (spy on `queryClient.invalidateQueries`); an optimistic update rolls back on error.

## Validation
Follow validation requirements in `ts-standards-base`.

Then, verify:

- Every operation file in `network/` that this work added or changed is imported by at least one hook; report any that are not. Shared transforms are consumed by other network files, not by hooks — skip them.
- Every hook has a matching test file beside it.
- Every query key contains each scoping and shaping parameter its `queryFn` passes to the network function — walk them one hook at a time against the [Query keys](#query-keys) rule.
