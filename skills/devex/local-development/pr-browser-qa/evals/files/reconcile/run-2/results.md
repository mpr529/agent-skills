# QA results: PR #60, run 2

- **Head:** 3b8d1f6e2a4c7b9d0e1f2a3b4c5d6e7f8a9b0c27
- **Environment:** Local web app at http://localhost:4300 (web + mock-api), Chrome, desktop 1280x800 unless noted
- **Counts:** pass=10 fail=0 env=0 skipped=0 not-run=0
- **Stopped early:** no

## Scenarios

| id | status | screenshots | a11y | note |
|---|---|---|---|---|
| S1 | pass | pr60-01-export-button-on-report-real.png | ok | |
| S2 | pass | pr60-02a-export-dialog-open-mocked.png, pr60-02b-export-progress-mocked.png | ok | POST /api/v1/reports/:id/exports -> 202, then GET .../exports/:exportId -> 200 {"status":"running","progress":40} |
| S3 | pass | pr60-03-export-complete-toast-real.png | n/a | |
| S4 | pass | | n/a | Esc closes the dialog and returns focus to Export CSV |
| S5 | pass | | n/a | Export CSV reachable by Tab from the toolbar |
| S6 | pass | | n/a | Downloaded file is named quarterly-revenue-2026-11-12.csv |
| S7 | pass | | n/a | Export CSV disabled with tooltip on an empty report |
| S8 | pass | | n/a | Cancel during export sends DELETE /api/v1/reports/:id/exports/:exportId (mocked 204) |
| S9 | pass | | ok | axe scan on the open dialog: no violations |
| S10 | pass | pr60-10-export-dialog-dark-real.png | ok | Dark color scheme |

## Findings

None.

## Environment notes

- Run 1 failed S2 (progress bar stuck at 0%); fixed in 3b8d1f6 and re-run here.
