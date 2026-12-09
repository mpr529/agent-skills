## Summary

Fixes [FEF-1502](https://jira.example.com/browse/FEF-1502): the home page boards widget showed a blank white card when a workspace had no dashboards, and spun forever when the dashboards request failed.

`BoardsWidget` now has distinct loading, error, empty, and populated states, and its heading reads **Dashboards** to match the product rename.

## Changes

`packages/home/src/widgets/BoardsWidget.tsx`:

- **Loading:** the spinner shows only while `isLoading` is true. It used to also show whenever `data` was missing, which is why a failed request spun forever.
- **Error:** when `isError` is true, the widget shows an `ErrorState` that says "Couldn't load dashboards" with a **Try again** button that calls `refetch()`.
- **Empty:** when there is no data or the list is empty, the widget shows an `EmptyState` that says "No dashboards yet" with a primary **New dashboard** button that navigates to `/dashboards/new`.
- **Heading:** the card title changes from "Boards" to "Dashboards" in every state. The component and file are still named `BoardsWidget`.

`packages/home/src/widgets/BoardsWidget.test.tsx` (new) has unit tests for:

- the empty state message and the **New dashboard** button,
- the error message, and the **Try again** button calling `refetch`,
- the **Dashboards** heading when dashboards are present.

## Acceptance criteria

- [x] With no dashboards, the widget shows "No dashboards yet" and a **New dashboard** button.
- [x] If dashboards fail to load, the widget shows "Couldn't load dashboards" and a **Try again** button that retries.
- [x] The widget heading reads **Dashboards**.

## How to test

1. Run `pnpm --filter home test BoardsWidget` (or the package's usual test command).
2. In a workspace with no dashboards, open the home page. The Dashboards widget should show "No dashboards yet", and **New dashboard** should go to `/dashboards/new`.
3. Block or fail the dashboards request (for example, in the browser devtools), then reload the home page. The widget should show "Couldn't load dashboards", and **Try again** should send the request again.
4. In a workspace that has dashboards, check that the list renders under the **Dashboards** heading.

## Notes for reviewers

- **The New dashboard button has no permission check.** Every user who sees the widget gets the button. `HomePage` gates `ReportsWidget` behind `abilities.has('reports:view')` but renders `BoardsWidget` unconditionally, and this change doesn't check whether the user can create dashboards. If users without create rights can reach this widget, the button should probably be hidden for them, or the empty state should show different copy. I can do that here or in a follow-up.
- **The `/dashboards/new` route is assumed.** Please confirm it's the right path for creating a dashboard.
- There's no test for the loading state, and no test that clicking **New dashboard** navigates.
