# QA plan: PR #61 (Add date range filter to the Activity log)

- **Head:** 7f1a3c5e7b9d2f4a6c8e0a2b4d6f8a1c3e5b7d92
- **Worktree:** ../workbench-pr-61-qa
- **App URL:** http://localhost:4300; change appears at /activity
- **Test user:** Demo Admin ("Continue as Demo Admin" on the login page), in "Demo workspace", which has activity in the last 30 days
- **Signed-in check:** The avatar menu in the top-right corner shows "Demo Admin" and the URL doesn't match /login
- **Optional checks:** a11y on (new filter control; config checks.a11y is true); matrix off (no layout changes)

## Scenarios

| id | title | real/mocked | setup (mocks, data) | steps | expected result (exact copy) | screenshot slug |
|---|---|---|---|---|---|---|
| S1 | Default range is Last 7 days | real | none | Open Demo workspace > Activity | Filter reads "Last 7 days"; URL has `?range=7d` | default-last-seven-days |
| S2 | Switch to Last 30 days | real | none | Choose "Last 30 days"; reload | List reloads; URL `?range=30d`; choice survives a reload | last-thirty-days-selected |
| S3 | Custom range with end before start | real | none | Choose Custom, start 2026-11-10, end 2026-11-01, click Apply | Inline error "End date must be on or after the start date." and Apply stays disabled | custom-range-end-before-start |
| S4 | No activity in range | mocked | `GET /api/v1/workspaces/:id/activity` -> 200 `{"items": []}` | Choose Last 7 days | "No activity in this date range." | no-activity-in-range |
| S5 | Activity request fails | mocked | `GET /api/v1/workspaces/:id/activity` -> 500, then 200 on retry | Choose Last 30 days, then click Retry | "Couldn't load activity." with a Retry button that sends the request again | activity-load-error-retry |

## Covered by automated tests

- Range-to-query mapping (`7d`, `30d`, custom): `src/activity/DateRangeFilter.test.tsx`

## Notes

- Mocks match on the path only; the `from` and `to` query values change per run.
