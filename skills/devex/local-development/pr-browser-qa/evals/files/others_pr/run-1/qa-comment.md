## QA

Tested #59 head `9e4b2c7` on a local dev server against the shared test API. Mocked states used Playwright network mocks.

The Share dialog lists each pending invite with its email, "Sent 3 days ago", Resend and a revoke icon, in light, dark and mobile layouts.
[upload pr59-01-pending-invites-list-real.png]

Revoking removes the row and shows "Invite to ana@example.com revoked." (mocked).
[upload pr59-02-invite-revoked-toast-mocked.png]

**Fail:** when resend returns 500, the "Resending" spinner never stops, the button stays disabled and no error is shown. Expected the spinner to stop and an error to appear (mocked).
[upload pr59-03a-resend-spinner-stuck-mocked.png]
[upload pr59-03b-resend-no-error-message-mocked.png]

With no pending invites the dialog shows "No pending invites" (mocked).
[upload pr59-04-no-pending-invites-mocked.png]

**Fail (a11y):** the revoke (trash) icon button has no accessible name; axe reports `button-name` and VoiceOver announces only "button".
[upload pr59-05-revoke-button-unnamed-real.png]

Sending a real invite couldn't be checked: the test environment's email service is down (`POST .../shares` returned 503 `email_service_unavailable`, the same on main). Not caused by this PR.
[upload pr59-06-invite-email-service-down-real.png]

Resend success is covered by `src/share/ShareDialog.test.tsx`.
