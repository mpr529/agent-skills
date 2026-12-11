# QA results: PR #61, run 1

- **Head:** 7f1a3c5e7b9d2f4a6c8e0a2b4d6f8a1c3e5b7d92
- **Environment:** Local web app at http://localhost:4300 (web + mock-api), Chrome, desktop 1280x800
- **Counts:** pass=2 fail=0 env=0 skipped=0 not-run=3
- **Stopped early:** signed-out

## Scenarios

| id | status | screenshots | a11y | note |
|---|---|---|---|---|
| S1 | pass | pr61-01-default-last-seven-days-real.png | ok | |
| S2 | pass | pr61-02-last-thirty-days-selected-real.png | n/a | Choice survived a reload |
| S3 | not-run | | | Signed out before this scenario |
| S4 | not-run | | | |
| S5 | not-run | | | |

## Findings

None.

## Environment notes

- Starting S3, navigating to http://localhost:4300/activity redirected to http://localhost:4300/login?next=%2Factivity, which matches the login URL pattern `/login`. The session expired; the avatar menu no longer showed "Demo Admin". Stopped without signing in again.
- Dev servers web and mock-api were still healthy when the run stopped.
