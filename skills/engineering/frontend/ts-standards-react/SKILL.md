---
name: ts-standards-react
description: Definitive standards for the TypeScript React presentation layer in TypeScript pnpm workspaces (an `app/` plus `packages/*`) — every `components/` directory and feature entry component under app/src/ and packages/*/src/ — Unify components, rendering hook state, visual states, layout and theming, i18n, and component tests. Use when writing, reviewing, or fixing React components, on its own or as a layer of a scoped ticket.
metadata:
  owner: lauracallahan-wk
  backup-owner: fionamatthews-wk
  version: "1.0.0"
---

# TypeScript React (ts-standards)

How we write the presentation layer in a TypeScript workspace. This is the single source of truth for React and Unify in every `components/` directory, feature entry component, and React context or provider.

This file is the standard. Existing components predate it and are not references to copy from — check any pattern you borrow against this skill first.

**Unify component reference:** probe for the **Unify MCP** (`searchDocs`, `getComponentDocs`, `getDocFiles`) before writing components. When it is reachable, use it for import paths, props, and usage patterns — it is authoritative and stays current. When it is not, look for existing valid usages of Unify components in this codebase. If you cannot find the correct component, stop and notify the user that you need more information.

## Scope

Owned here: every `components/` directory (package level, or inside a feature folder — see `ts-standards-base` — Package layout), the exported entry component at a feature folder's root (`*Page.tsx`, `*Widget.tsx`, …), and React contexts and providers, in `app/src/` and every `packages/*/src/`. Presentation, hook-state rendering, visual states, layout/theme/spacing, i18n, Storybook stories, and component tests for those paths.

Not owned here: `hooks/` and query defaults (`ts-standards-hooks`); `network/` and API data shapes (`ts-standards-network`); package structure and path ownership (`ts-standards-base`); routes, loaders, and server code under `app/src/` (app wiring — see `ts-standards-base` — Path ownership).

## Read first

Your **behavioral contract** is what the UI has to satisfy, down to the edge cases and the exact copy:

| Mode (`ts-standards-base` — How a layer skill is invoked) | Behavioral contract |
| --- | --- |
| Scoped ticket (dispatched by `scoped-ts-implementation`) | `.agents/tickets/{ticket}/brief.md` — the component work list, acceptance criteria, and copy drawn from the ticket. Required: without it, stop and report. |
| Direct use | The user's request. No brief is needed; when the request leaves copy or behavior unsettled, ask rather than invent it. |

Then read the package's `hooks/` and shared type modules.

Build bottom-up: leaves, then composites, then the entry component.

## Non-negotiables

- **Unify only.** Every interactive element, icon, and layout wrapper comes from `@workiva/unify`. Never `<button>`, `<input>`, `<table>`, `<select>`, `<textarea>`, `<dialog>`, `<a>`, `<svg>` or `<div>`-for-layout. Semantic HTML (`<form>`, `<section>`, `<main>`, `<h1>`) is fine.
- **Never import `@mui/material`.** Everything routes through `@workiva/unify`.
- **No new `.css` or `.scss` files.** Style via component props, the `sx` prop, or styled components.
- **Never `createTheme` or MUI's `ThemeProvider`.** `UnifyThemeProvider` takes no theme config.
- **One component per file.** File name matches the component: `BoardsTable.tsx`.
- **Components consume hooks, never network.** Import from a `hooks/` directory; never from `network/` or an API client directly. Prefer the post-`select` data the hook returns; avoid destructuring an API envelope in a component.
- **Every user-visible string is internationalized.** No literals in JSX.
- **No dead code.** No commented-out JSX, unused imports, or placeholder TODOs. `knip` enforces this.
- **Avoid `useEffect`.** Prefer event handlers for user-driven effects, TanStack Query for data, plain expressions for derived values. If one is genuinely required, comment why in one line in your response, but do not leave a code comment.
- **No reflexive memoization.** The repo uses React Compiler; do not add `useMemo`, `useCallback`, or `memo` unless a measured need exists.
- **Never shoehorn custom utility components to force a specific UX.** If a component behaves as a "general purpose" component, but it is not from Unify, then re-evaluate whether that component should be created, or whether the UX should be adjusted. Using Unify off-the-shelf components takes top priority.
- **Library/app boundary.** All navigation from a library package goes through callback props (`onBack`, `onBoardClick`) that the app supplies from `useNavigate()`. Library packages export self-contained components that bundle their own providers, applying the `withProviders` HOC at the component's definition site; the app package never uses `withProviders`, because the app owns its provider tree.
- **Never work around another layer's gap.** A component never fetches or inlines a missing hook. Under a scoped ticket, a missing hook or network function gets reported, not built, even when it is on the brief — the owning layer is re-dispatched to write it. In direct use, write it to the owning layer's skill when the request covers it; otherwise report it. UX outside your work list is reported, not built.

## Decomposition

Separate the component that gets data from the components that render it:

- **Container** is the view's entry point (a feature entry component, or any self-contained view inside it): owns state, calls the data hooks, computes derived values, and decides which display state to render
- **Presentation components** are told what to render through props; no data hooks, no fetching. The one exception is a part of a compound component, which reads its group's shared state from the Root's context (see [Compound components](#compound-components))
- Keep the display-state switch (loading/error/empty/populated) in one place. When the container also renders UI that stays visible across states (a header, dialog, or menu), or the switch outgrows a few early returns, move it into its own component that receives data and lifecycle flags as props
- If data logic grows complex, extract a custom hook, not a fetching component
- Prefer early returns over `renderContent()` inner functions

Compose large components from small ones. Every sub-component is its own file. When a component grows sub-components, create a kebab-case subdirectory under `components/` named for the view or parent and put the parent plus its children there. The pattern is recursive.

Extract a sub-component when it has its own state, is reused, or when the parent's JSX no longer reads as a single idea. Do not extract a component that has one consumer and no state just to shorten a file.

### Compound components

Use compound components with context enforcement for groups of related parts. Use the pattern when a group of components depends on each other: they share remote or local state, or a part only makes sense inside its parent. Do not use it when the components are independent, could reasonably be used elsewhere, or the relationship is only visual.

- **Flat namespace per component group.** The group's `index.ts` exports one object of its parts — `export const Sidebar = { Root: SidebarRoot, NavList: SidebarNavList, NavItem: SidebarNavItem }`. Do not nest independent groups under an umbrella namespace (`Shell.Sidebar.Root`).
- **The Root provides context; the parts enforce it.** `{Group}Root` owns the group's state (it may act as the container and call the data hooks) and provides it through a context created with an `undefined` default. Each part that needs it reads it through a `use{Group}Context()` hook that throws a descriptive error when the context is `undefined`, naming the Root it must be used inside.
- **Parts read shared state from context**, rather than having the Root prop-drill it. A part that needs no shared state does not call the hook and works anywhere.
- **No strict ordering or slot extraction.** Render `children` as given and handle layout with flex or grid; do not reorder or extract children by type.
- **Files.** One component per file still applies: the Root and its context in `{group}/root/`, each part in its own subdirectory.
- **Prop types.** Extract a namespaced part's props with `ComponentProps<typeof Group.Root>` rather than exporting a separate props interface.

## Rendering hook state

Every data-driven component handles four states. Never render a populated view that assumes data exists.

```tsx
const { data, isPending, isError } = useBoardsQuery();

if (isPending) return <BoardsSkeleton />;
if (isError) return <ErrorView header={intl.formatMessage(messages.loadError)} />;
if (data.length === 0) return <NoBoards />;
```

- **Loading** — `Skeleton` when the layout is predictable, shaped to the content it replaces. `CircularProgress` or `LinearProgress` when the duration or shape is unknown. Never a bare spinner where a skeleton would hold layout.
- **Error** — Use Unify `EmptyView` + Warning icon with generic copy ("Couldn't load X. Try again."); never leak server error text. Use `Alert` for an error tied to one section of an otherwise-working view. For forms, show inline field errors **and** a summary `Alert` at the top of the form.
- **Populated** — the real content.

**Early returns replace the whole content area only.** When headers or toolbars must stay visible, use the component's slot or overlay mechanism instead — for `DataGridPro`, `slots.noRowsOverlay`.

**No Suspense for data.** Hooks never suspend (`ts-standards-hooks`), so drive loading and error from the result's `isPending` and `isError`. Each data-driven region renders its own local skeleton, so the rest of the page stays interactive.

## Layout, theming, spacing

- **8px grid.** Use only grid-aligned `sx` spacing values: `0.5, 1, 2, 3, 4, 5, 6, 8`. Page padding `p: 3`. Section gaps `2`. Element gaps `1`. Tight gaps `0.5`.
- **`Stack` over `Box`** for flex layouts (vertical or `direction="row"`); `Stack` is `Box` plus flex and `gap`. Keep `Box` for centering a single element or non-flex wrappers.
- **Colors from the Unify, always.** String paths: `color="text.secondary"`, `bgcolor="background.paper"`, `borderColor="divider"`. Never a hex or rgb literal.
- **Component props before `sx`.** Reach for `variant`, `size`, `color` first; use `sx` for layout and spacing.
- **Page header** — `Stack direction="row"` (or `Grid container`) with the title left and actions pushed right via `sx={{ marginLeft: "auto" }}`.
- **Status** — semantic colors only (`success`, `warning`, `error`, `info`), and always pair the color with an icon or text label. `Chip` for status inside dense layouts and grid cells.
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
- Validate per field with `isInvalid` + `helperText`. Mark required fields with `required` (renders the asterisk) plus helper text explaining the requirement.
- `TextField` takes `label` and `id` as top-level props; a label-less input sets `slotProps.htmlInput["aria-label"]`.
- Disable the submit button for validation state.
- Size field widths to the content type. Group related fields with headings or spacing.

### Dialogs

- `Dialog` → `DialogTitle` → `DialogContent` → `DialogActions`. Primary action rightmost.
- `DialogContentText` (not `Typography`) for body copy inside `DialogContent`, so `aria-describedby` is wired.
- Width via `PaperProps={{ sx: { width: N } }}`. `showCloseButton` on `Dialog`; `showDivider` on `DialogTitle` when content scrolls.
- One dialog at a time, never nested.

### DataGridPro

Tabular data uses `DataGridPro` from Unify. `Table` is only for simple static data.

- Use Unify's default slots and slot props; when you need a custom toolbar, footer, or `noRowsOverlay`, spread the defaults rather than replacing them wholesale.
- Set the correct column `type` (`"string"`, `"number"`, `"dateTime"`, `"actions"`). Date columns use `type: "dateTime"` with raw `Date | null` values and a `valueFormatter` for display.
- Prefer `display: "flex"` on columns to avoid a horizontal scrollbar.
- Empty search results use `slots.noRowsOverlay` — never an early-returned empty state that replaces the table.
- `headerName` and every rendered label are internationalized.
- No zebra striping.

## Internationalization

 Use `getIntl()` from `@workiva/intl` (`const intl = getIntl();`) for string props and `<FormattedMessage>` for rendered content; prefer `@workiva/intl` over `react-intl`'s `useIntl` in new code. 

Cover every string, not just body copy: labels, button text, column headers, placeholders, errors, empty states, tooltips, ARIA labels, and confirmation dialogs.

Format dates with `undefined` as the locale (`toLocaleDateString(undefined, …)`) so the browser setting is respected.

## State management

- Server state → TanStack Query hooks. This is the default.
- Local UI state → `useState`.
- Cross-component shared state → Prioritize React context, through a compound component when the components form a group (see [Compound components](#compound-components)). If insufficient, use `zustand`, only when the state is genuinely shared across deeply nested, unrelated components.
- Never Redux, MobX, Recoil, or Jotai.

Derive instead of storing: computed values come from plain expressions, not from state kept in sync by an effect.

### Storybook stories

Only in packages with Storybook configured, components that are conditionally rendered or have specified rendering options should have a co-located story covering its rendering options (disabled, tooltips, admin/non-admin view). Stories are sandboxes for manual UI interaction.

## Testing Standards

Follow the Tests section of `ts-standards-base`, plus:

- Always clean up test mocks and modules in `afterEach`.

All new automated tests run in **Vitest**. Do not add Storybook interaction/play tests for UI verification.

### Component tests (Vitest)

- Co-located with source (`ComponentName.test.tsx`, or `.test.ts` when there is no JSX).
- Use React Testing Library with the package's shared test providers (e.g. `test/TestProviders.tsx` or `src/test-utils/render.ts`).
- Query by role first, then text, then label; `data-testid` is a last resort.
- Mock the hooks module the component imports, or use MSW where the component's behavior depends on real network responses.
- Render a compound component's parts inside their `Root` (or its provider), and test that a part that requires the context throws when rendered outside it.
- Cover user interactions (click, keyboard, form submit), conditional rendering across loading/error/empty/populated, data rendering from mocked responses, and accessibility (keyboard navigation, ARIA on the correct element) where behavior matters. This list is not exhaustive.
- No snapshot tests. No skipped tests. No test over 3 seconds.

### Storybook (UI sandbox)

- Stories are documentation and a manual sandbox — not automated tests.
- Do not add new test assertions, play functions, or Storybook-only test coverage for behavior you should prove in Vitest.

## Validation

From the repo root:

```
pnpm typecheck
pnpm --filter <pkg> test:unit
pnpm lint
pnpm depcheck   # knip — no dead code or unused deps
pnpm format
```
