---
name: ts-standards-react
description: "Workiva's required React UI standards: read this before writing, editing, rewriting, or reviewing any React component (.tsx) in a TypeScript repo, however simple the task looks. Workiva has house rules Claude can't guess: which @workiva/unify components to use (Dialog, Button, DataGridPro, Skeleton, EmptyView), @workiva/intl for every visible string, how loading, error, and empty states must look, button and dialog conventions, and how navigation works through callback props. Use it whenever the user wants something visible on screen built or changed. That includes a table, grid, dialog, form, list, menu, or page; translating UI text; fixing a blank, broken, or ugly view; replacing raw HTML or MUI; and writing Vitest/RTL component tests. Don't use it for code that isn't a component: data or query hooks, fetch/network functions, routing, Playwright e2e tests, build/bundle config, or non-React frameworks."
metadata:
  owner: lauracallahan-wk
  backup-owner: fionamatthews-wk
  version: "1.0.0"
---

# TypeScript React (ts-standards)

How we write the presentation layer in a TypeScript workspace. This is the single source of truth for React and Unify in every `components/` directory, feature entry component, and React context or provider.

This file is the standard. Existing components predate it and are not references to copy from — check any pattern you borrow against this skill first.

**Unify component reference:** probe for the **Unify MCP** before writing components. When it is reachable, use it for import paths, props, and usage patterns — it is authoritative and stays current. When it is not, look for existing valid usages of Unify components in this codebase. If you cannot find the correct component, stop and notify the user that you need more information.

## Scope

Owned here: every `components/` directory (package level, or inside a feature folder — see `ts-standards-base` — Package layout), the exported entry component at a feature folder's root, and React contexts and providers. Presentation, hook-state rendering, visual states, layout/theme/spacing, i18n, Storybook stories, and component tests for those paths.

Not owned here: `hooks/` and query defaults (`ts-standards-hooks`); `network/` and API data shapes (`ts-standards-network`); package structure and path ownership (`ts-standards-base`); routes, loaders, and server code (app wiring — see `ts-standards-base` — Path ownership).

## Read first

Your **behavioral contract** is what the UI has to satisfy, down to the edge cases and the exact copy:

| Mode (`ts-standards-base` — How a layer skill is invoked) | Behavioral contract |
| --- | --- |
| Scoped ticket (dispatched by `scoped-ts-implementation`) | `.agents/tickets/{ticket}/brief.md` — the component work list, acceptance criteria, and copy drawn from the ticket. Required: without it, stop and report. |
| Direct use | The user's request. No brief is needed; when the request leaves copy or behavior unsettled, ask rather than invent it. |

Then read the package's `hooks/` and shared type modules that are needed for this change.

## Non-negotiables

- **Unify only.** Every interactive element, icon, and layout wrapper comes from `@workiva/unify`. Never `<button>`, `<input>`, `<table>`, `<select>`, `<textarea>`, `<dialog>`, `<a>`, `<svg>` or `<div>`-for-layout. Semantic HTML (`<form>`, `<section>`, `<main>`, `<h1>`) is fine.
- **Never import `@mui`.** Everything routes through `@workiva/unify`.
- **No new `.css` or `.scss` files.** Style via component props, the `sx` prop, or styled components.
- **One component per file.** File name matches the component.
- **Components consume hooks, never network.** Import from a `hooks/` directory; never from `network/` or an API client directly. Use the post-`select` data the hook returns; do not destructure an API envelope in a component.
- **Every user-visible string is internationalized.** No literals in JSX.
- **No dead code.** No commented-out JSX, unused imports, or placeholder TODOs. `knip` enforces this.
- **Avoid `useEffect`.** Prefer event handlers for user-driven effects, TanStack Query for data, plain expressions for derived values.
- **Library/app boundary.** All navigation from a library package goes through callback props that the consuming app supplies, typically from its router.
- **Never work around another layer's gap.** A component never fetches or inlines a missing hook. Under a scoped ticket, a missing hook or network function gets reported, not built, even when it is on the brief — the owning layer is re-dispatched to write it. In direct use, write it to the owning layer's skill when the request covers it; otherwise report it. UX outside your work list is reported, not built.

## Decomposition

Separate the component that gets data from the components that render it:

- **Container** is the view's entry point (a feature entry component, or any self-contained view inside it): owns state, calls the data hooks, computes derived values, and decides which display state to render
- **Presentation components** are told what to render through props or React context; no data hooks, no fetching. See [Compound components](#compound-components)
- Keep the display-state switch (loading/error/empty/populated) in one place. When the container also renders UI that stays visible across states (a header, dialog, or menu), or the switch outgrows a few early returns, move it into its own component that receives data and lifecycle flags as props or React Context
- If UI logic grows complex, extract a UI-only hook (no query cache or network) into `components/`, not a fetching component. Data logic belongs in `hooks/`: use the existing hook or report the gap

Compose large components from small ones. Every sub-component is its own file. When a component grows sub-components, create a kebab-case subdirectory under `components/` named for the view or parent and put the parent plus its children there. The pattern is recursive.

Extract a sub-component when it has its own state, is reused, or when the parent's JSX no longer reads as a single idea. Do not extract a component that has one consumer and no state just to shorten a file.

### Compound components

Use compound components with context enforcement for groups of related parts. Use the pattern when a group of components depends on each other: they share remote or local state, or a part only makes sense inside its parent. Do not use it when the components are independent, could reasonably be used elsewhere, or the relationship is only visual.

- **Flat namespace per component group.** Only a group consumed outside its package needs an `index.ts`; there it exports one object of its parts — `export const Sidebar = { Root: SidebarRoot, NavList: SidebarNavList, NavItem: SidebarNavItem }`. Do not nest independent groups under an umbrella namespace (`Shell.Sidebar.Root`). A group used only inside its package imports its parts directly.
- **The Root provides context; the parts enforce it.** `{Group}Root` owns the group's state (it may act as the container and call the data hooks) and provides it through a context created with an `undefined` default. Each part that needs it reads it through a `use{Group}Context()` hook that throws a descriptive error when the context is `undefined`, naming the Root it must be used inside.
- **Parts read shared state from context**, rather than having the Root prop-drill it. A part that needs no shared state does not call the hook.
- **No strict ordering or slot extraction.** Render `children` as given.
- **Files.** One component per file still applies: the Root and its context in `{group}/root/`, each part in its own subdirectory.
- **Prop types.** Extract a namespaced part's props with a separate props interface.

## Rendering hook state

Every Tanstack data-driven component handles four states: empty data, valid data, pending, and error. Never render a populated view that assumes data exists.

- **Pending** — A Unify `Skeleton` component when the layout is predictable, shaped to the content it replaces. `CircularProgress` or `LinearProgress` when the duration or shape is unknown. Never a bare spinner where a skeleton would hold layout.
- **Error** — Use Unify `EmptyView` + Warning icon with generic copy ("Couldn't load X. Try again."); never leak server error text. Use `Alert` for an error tied to one section of an otherwise-working view. 

**Early returns replace the whole content area only.** When headers or toolbars must stay visible, use the component's slot or overlay mechanism instead — for `DataGridPro`, `slots.noRowsOverlay`.

## Layout, theming, spacing
Base this on Unify MCP data where available. If not available:

- **8px grid.** Use only grid-aligned `sx` spacing values: `0.5, 1, 2, 3, 4, 5, 6, 8`. 
- **`Stack` over `Box`** for flex layouts (vertical or `direction="row"`); `Stack` is `Box` plus flex and `gap`. Keep `Box` for centering a single element or non-flex wrappers.
- **Colors from the Unify, always.** String paths: `color="text.secondary"`, `bgcolor="background.paper"`, `borderColor="divider"`. Never a hex or rgb literal.
- **Make it look finished.** Alignment, spacing rhythm, and consistent widths are part of the work, not polish for later.

### Buttons

- At most 3 `variant="contained"` buttons per page; one is the goal.
- Primary action `variant="contained"`, cancel `variant="outlined"`.
- Destructive: `color="error"` when unrecoverable, `color="warning"` when recoverable.
- Labels are a verb or verb+noun, 1–2 words, under 20 characters.
- Right-align in dialogs and wizards. Group with `Stack direction="row" spacing={1}`.
- Icon-only `IconButton` is always wrapped in `Tooltip`. A disabled control inside a `Tooltip` is wrapped in a `<span>` so the tooltip works in Safari/WebKit.
- `Button` performs actions; `Link` navigates. Never swap them. A callback-driven action-link is `<Link component="button" onClick={handler}>`.

### Forms

- `<Box component="form" onSubmit={handleSubmit}>` — there is no Form component. Call `event.preventDefault()`.
- Validate per field. Mark required fields with `required` (renders the asterisk) plus helper text explaining the requirement.

### Dialogs

- `Dialog` → `DialogTitle` → `DialogContent` → `DialogActions`. Primary action rightmost.
- `DialogContentText` (not `Typography`) for body copy inside `DialogContent`, so `aria-describedby` is wired.
- Width via `PaperProps={{ sx: { width: N } }}`. `showCloseButton` on `Dialog`; `showDivider` on `DialogTitle` when content scrolls.

### DataGridPro

Tabular data uses `DataGridPro` from Unify. `Table` is only for simple static data.

- Use Unify's default slots and slot props
- Set the correct column `type` (`"string"`, `"number"`, `"dateTime"`, `"actions"`). Date columns use `type: "dateTime"` with raw `Date | null` values and a `valueFormatter` for display.
- `headerName` and every rendered label are internationalized.

## Internationalization

 Use `getIntl()` from `@workiva/intl` (`const intl = getIntl();`) for string props and `<FormattedMessage>` for rendered content; prefer `@workiva/intl` over `react-intl`'s `useIntl`.

Cover every string, not just body copy: labels, button text, column headers, placeholders, errors, empty states, tooltips, ARIA labels, and confirmation dialogs.

Where this section leaves an intl question unclear (dates, numbers, plurals, message formatting), defer to the `workiva-intl` skill.

## State management

- Server state → TanStack Query hooks. This is the default.
- Local UI state → `useState`.
- Cross-component shared state → Prioritize React context through a compound component when the components form a group (see [Compound components](#compound-components)). If insufficient, use `zustand` or whatever state management library is used in repo, only when the state is genuinely shared across deeply nested, unrelated components.

## Testing Standards

Follow the Tests section of `ts-standards-base`, plus:

- Cover user interactions (click, keyboard, form submit), conditional rendering across loading/error/empty/populated, data rendering from mocked responses, and accessibility (keyboard navigation, ARIA on the correct element) where behavior matters. This list is not exhaustive.

## Validation
Follow validation requirements in `ts-standards-base`.

Verify
- Every component file has matching test file beside it
