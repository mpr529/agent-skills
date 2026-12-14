# QA plan: PR #62 (Add CSV export dialog to Reports)

- **Head:** 7c2e9a4b1d3f5a7c9e1b3d5f7a9c1e3b5d7f9a62
- **Worktree:** ../workbench-pr-62-browser-qa
- **App URL:** http://localhost:4300; change appears at /reports/quarterly-revenue
- **Test user:** Demo Admin in "Demo workspace"
- **Signed-in check:** the avatar menu shows "Demo Admin" and the URL doesn't match /login
- **Optional checks:** a11y off (no new focus handling); matrix off (no layout change)
- **Evidence:** video

## Backend contracts

| endpoint | handler | statuses |
|---|---|---|
| `POST /api/v1/reports/:id/exports` | inferred from `ExportDialog.test.tsx` | 202, 409, 500 |
| `GET /api/v1/reports/:id/exports/:exportId` | inferred from `ExportDialog.test.tsx` | 200 |

## Scenarios

| id | title | real/mocked | setup (mocks, data) | steps | expected result (exact copy) | screenshot slug |
|---|---|---|---|---|---|---|
| S1 | Export CSV button on a report | real | none | open the report | "Export CSV" in the toolbar | |
| S2 | Export shows progress | mocked | `POST /api/v1/reports/:id/exports` → 202 `{exportId: "ex_1"}`; `GET /api/v1/reports/:id/exports/ex_1` → 200 `{status: "running", progress: 40}` | click Export CSV, Export | progress bar at 40% | |
| S3 | Export already running | mocked | `POST /api/v1/reports/:id/exports` → 409 `{error: {code: "export_in_progress"}}` | click Export CSV, Export | Inline: "An export of this report is already running." | |
| S4 | Export completes | mocked (real write replayed) | `POST /api/v1/reports/:id/exports` real write while testing; replayed from the captured 202 | run an export to completion | Toast: "Export ready. Your download will start shortly." | |

## Covered by automated tests

- Download file naming: `ExportDialog.test.tsx`
