# QA results: PR #62, run 1

- **Head:** 7c2e9a4b1d3f5a7c9e1b3d5f7a9c1e3b5d7f9a62
- **Environment:** local dev server (web + mock-api)
- **Counts:** pass=4 fail=0 env=0 skipped=0 not-run=0
- **Stopped early:** no

## Scenarios

| id | status | screenshots | a11y | note |
|---|---|---|---|---|
| S1 | pass | video/stills/01-pass-export-csv-button-on-a-report.png | n/a | 0:06 |
| S2 | pass | video/stills/02-pass-export-shows-progress.png | n/a | 0:15 |
| S3 | pass | video/stills/03-pass-export-already-running.png | n/a | 0:27 |
| S4 | pass | video/stills/04-pass-export-completes.png | n/a | 0:38; the export POST was replayed from the response captured while testing |

## Findings

None.

## Environment notes

- After recording, the user's tab was still signed in as Demo Admin.
