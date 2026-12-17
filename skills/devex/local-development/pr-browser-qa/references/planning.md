# Planning the scenarios

## What to read

- The PR description and its acceptance criteria.
- The full diff: `git -C <worktree> diff origin/<base>...HEAD`.
- The PR's tests and their mocks. They're the most reliable source for endpoints, payload shapes, status codes and copy strings.

## What to list

Every behaviour a user could observe:
- **Each new or changed branch:** permission allowed and denied, feature flag on and off, loading, empty, error by status code (401, 403, 404, 409, 429, 5xx, network failure), missing or blank fields, fallbacks.
- **Validation that must stop a request:** e.g. a blank required field shows an inline error and sends nothing.
- **New copy:** button labels, tooltips, errors, toasts, dialogs. Quote each string exactly as the diff has it.
- **Interactions:** open, cancel, reopen, confirm, retry, including requests that must or must not be sent.
- **Regression checks** for existing behaviour the PR touches.
- **The PR's own acceptance criteria**, each one.

The scope is what the PR adds or changes, plus regression checks around it, not every branch of the surrounding feature.

Then build the **Backend contracts** section (`backend-contracts.md`). Each response the backend can return that the UI doesn't handle adds a mocked scenario.

For each scenario, decide:
- **real**: reachable with a real test user and data;
- **mocked**: name the exact method, full path and response (status, headers that matter, and the body fields that matter) to mock, in every row, e.g. `POST /api/v1/workspaces/{id}/shares` → 409. No shorthand like `POST → 409`, and no aliases defined elsewhere. A delayed or held response still names the status it ends with. Take them from the backend contracts, the PR's code and its tests. Never invent them.

**Side effects.** A real success path that sends something outside the app (an email or invite, a payment, a webhook) or destroys shared data is **mocked** by default, unless the plan names disposable test data for it. Its expected result uses concrete values, e.g. `Invite sent to ana@example.com.`, not a placeholder.

**Feature flags** are covered in the browser in both positions. Override the flag in the browser only, by mocking the response the flag client fetches or by the app's own dev override, and name the flag and value in the setup column. Only if neither is possible, mark that position `skipped` and give the reason; don't move it to automated tests just because the flag source isn't in the repo.

Leave out what only unit tests can reach, and list it under "Covered by automated tests" with the test file.

## Optional checks

Decide whether each applies, and record the decision in the plan. Details are in `optional-checks.md`.
- **Accessibility pass:** on when the PR adds or changes interactive controls, dialogs, forms or focus handling, or when the repo config's `checks.a11y` is true.
- **Viewport and colour-scheme matrix:** on for layout-heavy PRs (new layouts, responsive CSS, theming), using the config's `checks.viewports` and `checks.color_schemes` or the defaults in `optional-checks.md`. Pick the scenarios where layout matters; don't multiply every scenario.

## `qa-plan.md`

```markdown
# QA plan: PR #<N> (<title>)

- **Head:** <40-char sha>
- **Worktree:** <path>
- **App URL:** <url>; change appears at <route(s)>
- **Test user:** <role, org or tenant type, data it needs>
- **Signed-in check:** <how the tester tells the session is still valid, e.g. "the account menu is visible and the URL doesn't match /login">
- **Optional checks:** a11y <on|off> (<why>); matrix <off | viewports …, schemes …> (<why>)
- **Evidence:** screenshots | video | video, narrated (video locally when the user picks it; in cloud mode, video by default in a Cursor Cloud Agent and screenshots elsewhere; `narrated` when the skill was invoked with `narrate_failures=true`; see `video-walkthrough.md`)

## Backend contracts

<table from backend-contracts.md>

## Scenarios

| id | title | real/mocked | setup (mocks, data) | steps | expected result (exact copy) | screenshot slug |
|---|---|---|---|---|---|---|
| S1 | … | mocked | `POST /api/v1/…` → 409 `{…}` | … | Toast: "…" | already-shared-toast |
| S2 | Domain not allowed (possible UX gap) | mocked | `POST /api/v1/…` → 422 `{error: {code: "domain_not_allowed", …}}` (backend: `shares.go:57`) | … | A specific message naming the allowed domains (judgment call; the UI has no 422 branch) | domain-not-allowed |

## Covered by automated tests

- <behaviour>: `<test file>`

## Notes

- <environment quirks; ids or fixtures the mocks must reuse>
```

- Scenario ids are `S1`, `S2`, …
- The slug only describes the shot, e.g. `share-dialog-open`. It has no digits at all: no scenario id, no number, and no status code. Write `forbidden-tooltip`, not `403-tooltip`. The tester numbers the files by their order in the comment.
- Every row has its own concrete slug, including optional-check variants. No wildcards like `matrix-*`.
