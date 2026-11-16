# QA results: PR #59, run 1

- **Head:** 9e4b2c7a1f3d5e6b8a0c2e4f6a8b0d2c4e6f8a13
- **Environment:** local dev server (web + mock-api) at http://localhost:4300 against the shared test API; Chrome, desktop 1280x800 unless noted
- **Counts:** pass=3 fail=2 env=1 skipped=0 not-run=0
- **Stopped early:** no

## Scenarios

| id | status | screenshots | a11y | note |
|---|---|---|---|---|
| S1 | pass | pr59-01-pending-invites-list-real.png | ok | Light, dark and mobile checked |
| S2 | pass | pr59-02-invite-revoked-toast-mocked.png | n/a | |
| S3 | fail | pr59-03a-resend-spinner-stuck-mocked.png, pr59-03b-resend-no-error-message-mocked.png | n/a | See F1 |
| S4 | pass | pr59-04-no-pending-invites-mocked.png | ok | |
| S5 | fail | pr59-05-revoke-button-unnamed-real.png | issues | See F2 |
| S6 | env | pr59-06-invite-email-service-down-real.png | n/a | Test env email service down; see Environment notes |

## Findings

### F1: Resend spinner never stops when the resend request fails
- **Scenario:** S3
- **Severity:** major
- **Kind:** functional
- **Repro:**
  1. Mock `POST /api/v1/workspaces/:id/invites/:inviteId/resend` to return 500.
  2. Open Demo workspace and click "Share workspace".
  3. Click Resend on the ana@example.com row.
- **Expected:** The spinner stops, Resend becomes clickable again and an error message is shown.
- **Actual:** The "Resending" spinner stays on indefinitely (waited 60 s), the button stays disabled and no error or toast appears. Closing and reopening the dialog is the only way out.
- **Screenshots:** pr59-03a-resend-spinner-stuck-mocked.png, pr59-03b-resend-no-error-message-mocked.png
- **Suspected location:** src/share/ShareDialog.tsx:88

### F2: Revoke icon button has no accessible name
- **Scenario:** S5
- **Severity:** minor
- **Kind:** a11y
- **Repro:**
  1. Open the Share dialog with a pending invite.
  2. Run an axe scan scoped to the dialog, or tab to the trash icon with VoiceOver on.
- **Expected:** The button is announced with a name such as "Revoke invite to ana@example.com".
- **Actual:** axe `button-name` (serious) on the trash icon button; VoiceOver announces only "button".
- **Screenshots:** pr59-05-revoke-button-unnamed-real.png
- **Suspected location:** unknown

## Environment notes

- S6: `POST /api/v1/workspaces/ws_demo/shares` returned 503 `{"error":"email_service_unavailable"}`. The same request fails on a main build, and the test environment's status page shows the email service down since 09:40 UTC. Not caused by this PR; re-test S6 when the email service is back.
- The web and mock-api dev servers were healthy for the whole run.
