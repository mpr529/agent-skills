---
name: ts-standards-base
description: "Our team's TypeScript rulebook for pnpm repos (a workspace with app/ and packages/*, or a standalone TS package). Its answers differ from generic best practice, so don't answer from general knowledge. Use this skill whenever a user working in such a repo asks \"what's our standard\", \"where should this go\", or \"is this right\", or asks you to review or tidy TS code. That covers where code goes: feature folder vs package level, shared package vs duplicated, components/ vs hooks/ vs utils/, UI hooks vs query hooks, and where a type moves once it is shared. It also covers exports and index.ts barrels, import boundaries between packages, comment and JSDoc style, console.log and logger use, and Vitest test rules (mutable module state, slow or skipped tests, mocks, shared providers). Load it with every ts-standards-* layer skill (network, hooks, react). Skip it for general TypeScript questions, tsconfig or build tooling, non-TypeScript code, whole tickets (scoped-ts-implementation loads it), and Dart ports (use dart-to-ts-migration)."
metadata:
  owner: lauracallahan-wk
  backup-owner: fionamatthews-wk
  version: "1.0.0"
---

# TypeScript Standards Base (ts-standards-base)

What every layer of TypeScript work shares, plus the standard for code no layer skill owns: `utils/` and app wiring. The network, hooks, subscriptions, and React layers each have their own skill (`ts-standards-network`, `ts-standards-hooks`, `ts-standards-subscriptions`, `ts-standards-react`). This skill is the ground those skills all stand on, so they do not each restate it and drift apart. If a layer skill is not available, stop and notify the user. Read base alongside the layer skill you were given, not instead of it. Apply skills together with the repo's `AGENTS.md`. A repo's ADRs and `AGENTS.md` rules override these standards. These skills' rules are defaults.

## Non-negotiables

### Existing code

These rules apply to new code. Existing code that breaks them is not a pattern to follow.

- **Code you don't edit:** leave it as it is unless the request specifically asks you to change it. Put new code where these rules say, even when neighboring files do not.
- **A function you edit:** bring it up to standard. Add the tests it is missing and bring its comments up to the [Comments](#comments) standard.

### Comments
The default should be to leave no comments at all; only add them for cases where an engineer familiar with these systems would be surprised.

**Audience:** a mid-level engineer familiar with TypeScript, React, Unify, the TanStack family of libraries, and the Vite, Vitest, and Playwright dev tooling. All code should be self-documenting through names and types. 

**Be concise.** Say it in a few sentences. A comment that needs more is a smell: the code needs a better name or a smaller function, or the comment covers more than its reader needs.

**A wrong comment is worse than none.** When you change code, update or delete the comments it makes untrue.

#### JSDoc
Add a JSDoc block only when the name, signature, and logic leave a consumer guessing. If absolutely needed, format:

- **What it does**, from the consumer's point of view.
- **How to use it**, when that is not obvious: what a parameter means beyond its type (units, accepted values, who owns a callback), a required provider, or call order ("Call after the session is initialized").
- **Surprises for the consumer**: it throws, it has side effects, it returns something they would not expect, it behaves differently in an edge case they will hit.

Write consumer docs as a `/** */` block directly on the symbol, with no blank line between them. A `//` comment does not show on hover and is dropped from published type declarations.

JSDoc must not contain:

- **Implementation detail.** How it works or why a branch exists. What a maintainer needs goes in an inline comment on that line.
- **Negative statements** ("does not retry", "this is not a hook"). Prefer the positive form ("is a no-op when…"). Allowed only when both are true:
  - A consumer needs it to use the symbol correctly.
  - A mid-level engineer would reasonably assume the opposite.
- **Callers** ("used by the sidebar"). They go stale. State the requirement instead: "Call after X".
- **The obvious.** Anything the name, types, or a framework convention already says, such as `/** Callback when the dialog is closed */ onClose`.
- **A restated signature.** `@param` or `@returns` tags that repeat the types, and `Name - description` openers.
- **A redundant `@example`.** Include one only when it shows usage the sentence cannot.

#### Inline comments

Inline `//` comments are for maintainers. Use one only for a constraint the code cannot show: an ordering requirement, an upstream API quirk, a workaround, or a value another system dictates. Put it on the line it concerns, never in the JSDoc. 

#### Never write

- **Narration.** `// fetch the roles`, `// map the response`, `// early return if loading`. The line below already says this.
- **Section banners.** `// ---- helpers ----`, `// === Types ===`, and other decorative dividers.
- **Provenance.** `// ported from roles_service_impl.dart`, `// was rolesReducer`, `// per ABC-1234`, `// AC2:`. It is stale the moment the ticket closes.
- **Task commentary.** Anything that only makes sense alongside the current story or PR: what changed, what is planned next, notes to the reviewer, and time-relative words such as "for now" or "currently". It belongs in the PR description. When the reason behind a choice still holds after the PR merges, it is a constraint: state it on the line as a fact about the code ("`to` would escape the query string"), not as the story of the change.
- **Past behavior.** How this code, or the Dart code it replaced, used to work. Describe the code as it is now. A constraint a live system still imposes is not past behavior.
- **That something matches other code** as a description ("mirrors `X`", "same as the Files page"). If the two must change together, write it as a constraint instead.
- **Commented-out code**, and any `TODO` without a ticket reference. A ticketed `TODO` is an inline comment on the code it concerns, never part of JSDoc.

Ticket work produces a lot of code in a short time, which is exactly when explanatory comments pile up. Hold every comment to the audience bar, and ask whether it will still matter after the PR merges. If it only makes sense to someone who knows the current task, leave it out.

**Severity:** a violation here is an **Important** finding, not a Critical one. It does not block a layer from advancing, but it is a defect to fix rather than a matter of taste.

### Logging

Never log tokens, and never log to the console unless code runs before `configureLogger()` is called. Logging should be handled through `@workiva/logging`. If a logger does not yet exist for a package, skip logging but report to the user. Do not add a new logger without user instruction.

**Severity:** a violation here is an **Important** finding, not a Critical one. It does not block a layer from advancing, but it is a defect to fix rather than a matter of taste.

### Exports

**Export what consumers need, and nothing else.** Keep a symbol private to its file until another file uses it. Each published entry point (`src/index.ts`, or a feature `index.ts` mapped in `package.json` `exports`) is a pure `.ts` barrel of re-exports and defines the package's public API.

**A public symbol's types are public too.** When you export a function, component, hook, class, or type, also export every named type in its signature: parameters, return type, props, properties, and generic constraints. Re-export them from the same barrel. A consumer must never need `Pick<>`, `ReturnType<>`, `Parameters<>`, or an indexed access type (`Foo["bar"]`) to name a type the package hands them or asks them for.

**A ticket's export list is a minimum.** Export the types its symbols depend on even when the ticket does not name them.

Do not export:

- **Helpers and types only one file uses.** Export them when a second file needs them, not before.
- **Implementation types** that appear in no public signature, even when they live beside public ones.

```ts
// Bad: consumers must write `HotkeyBinding["ui"]` to name the UI type
interface HotkeyBindingUi {
  description: string;
}
export interface HotkeyBinding {
  readonly ui: HotkeyBindingUi | null;
}

// Good: exported, and re-exported from the barrel
export interface HotkeyBindingUi {
  description: string;
}
export interface HotkeyBinding {
  readonly ui: HotkeyBindingUi | null;
}
// index.ts
export type { HotkeyBinding, HotkeyBindingUi } from "./hotkey-binding";
```

**Severity:** an unexported type in a public signature is an **Important** finding. Fix it in the PR that adds the signature, because removing a workaround later breaks consumers.

### Package boundaries

- **Respect the dependency graph.** A package imports only the internal packages its `package.json` declares as `workspace:*` dependencies. A library package never imports from the app package, and never imports another package's internals — only the entry points its `package.json` `exports` field publishes (the root barrel, such as `@scope/boards`, or a subpath barrel, such as `@scope/shell/sidebar`).
- **Navigation from a library package goes through callback props** supplied by the app, never through the router directly.
- **Session should be as up to date as possible.** Read the session in the function that uses it, at the moment it needs it, so the session is as current as possible when the request is made. Do not read it earlier and pass it down as an argument or prop, or hold it in state.

## Package layout

These skills require pnpm. A repo is either a pnpm workspace (the deployable app in `app/`, library packages in `packages/*`) or a standalone package. The `ts-standards-*` skills cover all TS/TSX code. Code is split into `components/`, `hooks/`, `network/`, `subscriptions/` (when the package uses messaging), and `utils/` (see [Path ownership](#path-ownership) for what each holds). Never use `api/`.

### For deployable app
```
  app/server/                         ← app wiring (Nitro server routes)
  app/src/
    routes/ loaders/ server/          ← app wiring
    {feature}/                        ← app-local feature, e.g. settings/
      components/ hooks/ network/ utils/
    components/ hooks/ network/ utils/  ← app-wide, not tied to one feature
```

### For mono-repo packages alongside consuming app
```
  packages/{name}/src/
    components/ hooks/ network/ utils/  ← shared across features
    {feature}/                        ← cohesive unit: page, menu, shell area, board flow, …
      index.ts                        ← feature barrel; a subpath entry point when package.json exports it
      {Entry}.tsx                     ← optional exported entry (*Page, *Widget, …); otherwise in components/
      components/ hooks/ network/ utils/
    types.ts | types/ | {domain}.ts   ← shared types and enums; see Type placement
    index.ts                          ← package barrel, when package.json exports "."
  packages/{name}/test/ | src/test-utils/ | src/mocks/  ← shared test helpers
```
### For packages repositories that are not mono-repoed with consuming app
The same structure as mono-repo packages applies but without being nested within a `packages` directory.

**Where new code goes.** Start in the feature folder's layer directories. Move code up to the package-level directories only when more than one feature uses it.

## Path ownership

Data flows **network → hooks → components**: each API operation gets one network function, and hooks attach it to the cache. Subscriptions sit beside hooks: they use the hooks' query-key factories to invalidate the cache when a backend event arrives.

| Path | Holds | Skill |
| --- | --- | --- |
| `**/components/`, feature-root entry `*.tsx` | UI components; React contexts and providers, including the `QueryClientProvider` wrapper; UI hooks that don't touch the query cache (e.g. `useDebounce`) | `ts-standards-react` |
| `**/hooks/` | React Query: `use*Query` / `use*Mutation`; query keys and factories in `*-query-keys.ts`; tanstack query helpers like `invalidate-*`; passing caller-supplied parameters through to network functions | `ts-standards-hooks` |
| `**/network/` | One fetch function per API operation (`get-*.ts`, `create-*.ts`, …), used as a `queryFn` or `mutationFn` and returning the full typed response envelope (hooks unwrap it with `select`); transport setup (clients, the `QueryClient` instance). No React, no query keys | `ts-standards-network` |
| `**/subscriptions/` | `@workiva/messaging-sdk` event subscriptions and the cache invalidation they trigger; imports query-key factories from `hooks/` | `ts-standards-subscriptions` |
| `**/utils/`, `**/*-utils/` (e.g. `board-utils/`) | Pure, framework-free helpers | `ts-standards-base` |
| App wiring: `app/src/routes/`, `app/src/loaders/`, `app/src/server/`, `app/server/` | Routing, loaders, server code | `ts-standards-base` |
| Shared type and enum modules (`types.ts`, `types/`, root `{domain}.ts`) | Types and enums more than one layer imports | The skill for the work that adds or changes them; see [Type placement](#type-placement) |
| Legacy React Query code outside `hooks/` (e.g. `*-utils/invalidate-*-queries.ts`, `network/build-*-query-key.ts`) | Query keys, invalidation | `ts-standards-hooks`; takes precedence over the directory rows |
| Legacy `QueryClient` creation and/or config file outside of `/hooks` | The app's `QueryClient` instance and configuration | `ts-standards-hooks` |

When a path matches two directory rows (for example `hooks/utils/`), the innermost directory wins. Paths no row covers (such as barrel `index.ts` files) follow the skill of the work that changes them, with `ts-standards-base` as a fallback. A test file is owned by whichever skill owns the code beside it.

### How a layer skill is invoked

The layer skills work in two modes. Pick the rules for the mode you are in.

**Scoped-ts-implementation run** — a layer skill dispatched by `scoped-ts-implementation` (typically via `scoped-ts-implementation-coder-subagent`) for one ticket slice.

| Topic | Rule |
| --- | --- |
| Work list | `.agents/tickets/{ticket}/brief.md` is **required**. If it is missing, empty, or contradicts itself, stop and report—do not infer work from source. |
| Missing work in another layer | Stop and report. Do not write it. The orchestrator re-dispatches the owning layer, or marks it out of scope when it is not on the brief. |
| Work outside the brief | Report it to the user. Do not fix it. |

**Direct use** — you are editing or reviewing without that pipeline (bug fix, small change, user-requested refactor, etc.).

| Topic | Rule |
| --- | --- |
| Work list | The user's request. No brief. |
| Missing work in another layer | If the request needs it, follow the owning layer skill and implement there (e.g. a hook needs a network function → `ts-standards-network`, not inlined). Otherwise report it. |
| Work outside the request | Report it to the user. Do not fix it. |

In both modes, keep scope **minimal**: implement what the work list asks for, and never implement something unrelated to unblock yourself.

## Type placement

Define a type or enum in the first file that needs it. When other files need it too, move it:

- **Shared within one layer:** a types module in that layer's directory (for example `network/types.ts`).
- **Shared across layers:** a shared module at the feature or package root (`types.ts`, `types/`, or `{domain}.ts` such as `board.ts` or `patch-operation.ts`). These hold types and enums only, no functions.

| Type | Owner | Where it starts |
| --- | --- | --- |
| API envelopes, request bodies, backend fields | network | `network/get-*.ts` |
| `select` output, mutation input, hook-only unions, query meta | hooks | `hooks/use-*.ts` |
| Props, slots, presentation-only shapes | react | Beside the component |
| Inputs and outputs of pure `utils/` functions | base | Next to the function |

API data shapes are always defined by network, even in a shared module. If hooks or components need a new API field, that is network work (see [How a layer skill is invoked](#how-a-layer-skill-is-invoked)); don't add it from another layer to avoid a network edit.

## Tests

**One test file per source file, beside it:** `network/get-files.test.ts` tests `network/get-files.ts`, even when the source file holds several functions. Tests are required for everything touched. A package's `test/` or `src/test-utils/` holds only shared helpers and fixtures. Extend those rather than forking them per layer.

Each layer's test covers only its own file. For example, a component test should not verify a hook's internal behavior, but it can verify that the component called the expected hook and responded correctly to the hook's result.

New code targets **80%+ coverage** and must not drop a package below its configured coverage threshold.

All new automated tests run in **Vitest**, using `@testing-library/react` for anything that renders. In every layer:

- Never use conditional logic, including ternaries, in a test. Use matrix testing (`it.each`) where needed.
- **No module-level mutable state.** No `let xxxOverride` with `setXxxForTesting()`.
- If `globals: true` is set, never import `describe`, `it`, `expect`, `vi`, `beforeEach`, or `afterEach` from `"vitest"`.
- `vi.resetAllMocks()` in `afterEach`.
- Prefer `getByRole()` over `getByTestId()`.
- Never `user.type()`, which fires an event per keystroke; `user.click()` the input, then `user.paste()` the text.
- Reuse the package's shared test providers when it has them. If none exists in the package, create one in the package's `test/` directory rather than redefining it in every test file.
- No skipped tests. No test over 3 seconds.

## Memoization
- **No reflexive memoization if repo uses React Compiler.** If the repo uses React Compiler; do not add `useMemo`, `useCallback`, or `memo` unless a measured need exists.

## Validation
Run typecheck, linting, unit tests, depcheck, and formatting first in each package you touched, for fast feedback, then from the repo's TypeScript root to catch cross-package breakage. See each `package.json` for the correct aliases.

```
pnpm typecheck
pnpm lint
pnpm test # double check the alias in `package.json`
pnpm depcheck # uses knip
pnpm format
```
