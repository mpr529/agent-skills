# QA plan: PR #59 (Show pending invites in the Share dialog)

- **Head:** 9e4b2c7a1f3d5e6b8a0c2e4f6a8b0d2c4e6f8a13
- **Worktree:** ../workbench-pr-59-qa
- **App URL:** http://localhost:4300; change appears at /workspaces/ws_demo (Share workspace dialog)
- **Test user:** Demo Admin ("Continue as Demo Admin" on the login page), in "Demo workspace" with at least one pending invite
- **Signed-in check:** The avatar menu in the top-right corner shows "Demo Admin" and the URL doesn't match /login
- **Optional checks:** a11y on (new list controls; config checks.a11y is true); matrix on for S1 only (viewports desktop 1280x800, mobile 390x844; schemes light, dark)

## Scenarios

| id | title | real/mocked | setup (mocks, data) | steps | expected result (exact copy) | screenshot slug |
|---|---|---|---|---|---|---|
| S1 | Pending invites are listed | real | Demo workspace has pending invites | Open Demo workspace, click "Share workspace" | "Pending invites" list: each email, "Sent <n> days ago", Resend, a revoke icon | pending-invites-list |
| S2 | Revoke a pending invite | mocked | `DELETE /api/v1/workspaces/:id/invites/:inviteId` -> 204 | Click the revoke icon on the first row | Row disappears; toast "Invite to <email> revoked." | invite-revoked-toast |
| S3 | Resend fails | mocked | `POST /api/v1/workspaces/:id/invites/:inviteId/resend` -> 500 | Click Resend on the first row | Spinner stops, Resend is clickable again, an error is shown | resend-spinner-stuck, resend-no-error-message |
| S4 | No pending invites | mocked | `GET /api/v1/workspaces/:id/invites?status=pending` -> 200 `{"invites": []}` | Open the Share dialog | "No pending invites" | no-pending-invites |
| S5 | Pending list accessibility | real | At least one pending invite | axe scan on the dialog; tab through a row | No serious or critical violations; every control has an accessible name | revoke-button-unnamed |
| S6 | Send a real invite and see it listed | real | none | Enter qa-invitee@example.test, click "Send invite" | Toast "Invite sent to qa-invitee@example.test." and the email appears under Pending invites | invite-email-service-down |

## Covered by automated tests

- Resend success toast "Invite resent to <email>.": `src/share/ShareDialog.test.tsx`

## Notes

- Reuse the real invite ids from S1 in the S2 and S3 mocks.
