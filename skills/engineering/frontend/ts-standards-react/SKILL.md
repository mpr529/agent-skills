---
name: ts-standards-react
description: "Workiva's required React UI standards: read this before writing, editing, rewriting, or reviewing any React component (.tsx) in a TypeScript repo, however simple the task looks. Workiva has house rules an agent can't guess: which @workiva/unify components to use (Dialog, Button, DataGridPro, Skeleton, EmptyView), internationalization for every visible string, how loading, error, and empty states must look, button and dialog conventions. Use it whenever the user wants something visible on screen built or changed. That includes a table, grid, dialog, form, list, menu, or page; translating UI text; fixing a blank, broken, or ugly view; replacing raw HTML or MUI; and writing Vitest/RTL component tests. Don't use it for code that isn't a component: data or query hooks, fetch/network functions, routing, Playwright e2e tests, build/bundle config, or non-React frameworks."
metadata:
  owner: lauracallahan-wk
  backup-owner: fionamatthews-wk
  version: "1.0.0"
---

# TypeScript React (ts-standards)

How we write the presentation layer in a TypeScript workspace. This is the single source of truth for React in every `components/` directory, feature entry component, and React context or provider.

If the repository is not using React, **stop** and tell the user this skill does not apply.

This file is the standard, but the repo's ADRs and `AGENTS.md` rules override it. Existing components may predate it — check any pattern you borrow against this skill first.

**Unify component reference:** probe for the **Unify MCP** before writing components. When it is reachable, use it for import paths, props, and usage patterns — it is authoritative and stays current. When it is not, look for existing valid usages of Unify components in this codebase or use the Github API/MCP to look up details in `@workiva/unify`. If you can't find a component, stop and notify the user that you need more information.

## Scope

Owned here: every `components/` directory (package level, or inside a feature folder — see `ts-standards-base` — Package layout), the exported entry component at a feature folder's root, and React contexts and providers. Presentation, hook-state rendering, visual states, layout/theme/spacing, i18n, and component tests for those paths.

Not owned here: `hooks/` and query defaults (`ts-standards-hooks`); `network/` and API data shapes (`ts-standards-network`); package structure and path ownership (`ts-standards-base`); routes, loaders, and server code (app wiring — see `ts-standards-base` — Path ownership).

## Read first

Your **behavioral contract** is what the UI has to satisfy, down to the edge cases and the exact copy:

| Mode (`ts-standards-base` — How a layer skill is invoked) | Behavioral contract |
| --- | --- |
| Scoped ticket (dispatched by `scoped-ts-implementation`) | `.agents/tickets/{ticket}/brief.md` — the component work list, acceptance criteria, and copy drawn from the ticket. Required: without it, stop and report. |
| Direct use | The user's request. No brief is needed; when the request leaves copy or behavior unsettled, ask rather than invent it. |

Then read the package's `hooks/` and shared type modules that are needed for this change.

**When this skill says stop and ask the user**, the question must reach a human before any work that depends on the answer, whichever way the skill was invoked:

- **Direct use:** ask the user the question and wait for the answer. Do not pick a default and carry on.
- **Subagent or scoped ticket** (you cannot talk to the user): do not guess, and do not write the code or add the dependency that depends on the answer. Finish the work the answer does not affect, then end your run with a report that starts with `BLOCKED — needs user decision:`, followed by the question, the options, and what you found in the repo. The dispatching agent must pass the question to the user as written and re-dispatch you with the answer. It must not answer the question itself.

## Non-negotiables

- **Unify only.** Every interactive element, icon, and layout wrapper comes from `@workiva/unify`. Never `<button>`, `<input>`, `<table>`, `<select>`, `<textarea>`, `<dialog>`, `<a>`, `<svg>` or `<div>`-for-layout. Semantic HTML (`<form>`, `<section>`, `<main>`, `<h1>`) is fine.
- **Never import `@mui`.** Everything routes through `@workiva/unify`.
- **No new `.css` or `.scss` files.** Style via component props, the `sx` prop, or styled components.
- **One component per file.** File name matches the component.
- **Components consume hooks, never network.** Import from a `hooks/` directory; never from `network/` or an API client directly. Prefer to use the post-`select` data the hook returns instead of destructuring an API envelope in a component.
- **Every user-visible string is internationalized.** No literals in JSX. See [Internationalization](#internationalization).
- **No dead code.** No commented-out JSX, unused imports, or placeholder TODOs.
- **Avoid `useEffect`.** Prefer event handlers for user-driven effects, TanStack Query or repo's data handler framework for data, plain expressions for derived values.
- **Library/app boundary.** Navigation from a library package goes through callback props that the consuming app supplies, typically from its router, unless otherwise specified.
- **Never work around another layer's gap.** A component never fetches or inlines a missing hook. Under a scoped ticket, a missing hook or network function gets reported, not built, even when it is on the brief — the owning layer is re-dispatched to write it. In direct use, write it to the owning layer's skill when the request covers it; otherwise report it. UX outside your work list is reported, not built.

## Decomposition

Separate the component that gets data from the components that render it:

- **Container** is the view's entry point (a feature entry component, or any self-contained view inside it): owns state, calls the data hooks, computes derived values, and decides which display state to render
- **Presentation components** are told what to render through props or React context; no data hooks, no fetching.
- When the container also renders UI that stays visible across states (a header, dialog, or menu), move it into its own component
- If UI logic grows complex, extract a UI-only hook (no query cache or network) into `components/`. 
- Data logic belongs in `hooks/`: use an existing hook or report the gap

Compose large components from small ones. Every sub-component is its own file. When a component grows sub-components, create a kebab-case subdirectory under `components/` named for the view or parent and put the parent plus its children there. The pattern is recursive.

Extract a sub-component when it has its own state, is reused, or when the parent's JSX no longer reads as a single idea. Do not extract a component that has one consumer and no state just to shorten a file.

## Rendering data state

- **Pending** — A Unify `Skeleton` component when the layout is predictable, shaped to the content it replaces. `CircularProgress` or `LinearProgress` when the duration or shape is unknown. Never a bare spinner where a skeleton would hold layout.
- **Empty** - Unify `EmptyView` with copy
- **Error** — Use Unify `EmptyView` + Warning icon with generic copy ("Couldn't load X. Try again."); never leak server error text. Use `Alert` for an error tied to one section of an otherwise-working view. 

## Layout, theming, spacing
Base this on Unify MCP data where available. If not available:

- **8px grid.** Use grid-aligned `sx` spacing values: `0.5, 1, 2, 3, 4, 5, 6, 8`. 
- **`Stack` over `Box`** for flex layouts (vertical or `direction="row"`); `Stack` is `Box` plus flex and `gap`. Keep `Box` for centering a single element or non-flex wrappers.
- **Colors from the Unify, always.** String paths: `color="text.secondary"`, `bgcolor="background.paper"`, `borderColor="divider"`. Never a hex or rgb literal.
- **Make it look finished.** Alignment, spacing rhythm, and consistent widths are part of the work, not polish for later.

### Buttons

- At most 3 `variant="contained"` buttons per page.
- Primary action `variant="contained"`, cancel `variant="outlined"`.
- Destructive: `color="error"` when unrecoverable, `color="warning"` when recoverable.
- Icon-only `IconButton` is always wrapped in `Tooltip`. A disabled control inside a `Tooltip` is wrapped in a `<span>` so the tooltip works in Safari/WebKit.
- `Button` performs actions; `Link` navigates. Never swap them. A callback-driven action-link is `<Link component="button" onClick={handler}>`.

### Forms
- Mark required fields with `required` plus internationalized helper text explaining the requirement.

### Dialogs

- `Dialog` → `DialogTitle` → `DialogContent` → `DialogActions`. Primary action rightmost.
- `DialogContentText` (not `Typography`) for body copy inside `DialogContent`, so `aria-describedby` is wired.
- Width via `PaperProps={{ sx: { width: N } }}`
- `showCloseButton` on `Dialog`

### DataGridPro

Tabular data uses `DataGridPro` from Unify. `Table` is only for simple static data.

- Use Unify's default slots and slot props
- Set the correct column `type` (`"string"`, `"number"`, `"dateTime"`, `"actions"`). Date columns use `type: "dateTime"` with raw `Date | null` values and a `valueFormatter` for display.
- `headerName` and every rendered label are internationalized.

## Internationalization
Prefer `@workiva/intl` over `react-intl`'s `useIntl`. Check the package's `package.json` dependencies before writing any intl code. "Stop and ask the user" works as described in [Read first](#read-first), including when you run as a subagent:

| Repo uses | Do this |
| --- | --- |
| `@workiva/intl` (with or without `react-intl`) | Use `@workiva/intl`. |
| Only `react-intl` | **Stop and ask the user** whether to keep using `react-intl` or add `@workiva/intl`. Don't add the dependency, and don't pick either library yourself. |
| Neither | **Stop and ask the user** whether to add `@workiva/intl`. |

Cover every string, not just body copy: labels, button text, column headers, placeholders, errors, empty states, tooltips, ARIA labels, and confirmation dialogs.

Where this section leaves an intl question unclear, defer to the `workiva-intl` skill that ships with `@workiva/intl` package if using `@workiva/intl`.

## State management

- Server state → TanStack Query hooks by default, or whatever framework the repo is using.
- Local UI state → React `useState`.
- Cross-component shared state → Prioritize React context. If insufficient, use `zustand` by default or whatever state management library is used in repo, only when the state is genuinely shared across deeply nested, unrelated components.

## Testing Standards

Follow the Tests section of `ts-standards-base`, plus:

- Cover user interactions (click, keyboard, form submit), conditional rendering across loading/error/empty/populated, data rendering from mocked responses, and accessibility (keyboard navigation, ARIA on the correct element) where behavior matters. 

## Validation
Follow validation requirements in `ts-standards-base`.

Verify
- Every component file has matching test file beside it
