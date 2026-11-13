## QA

Tested #60 head `3b8d1f6` on a local dev server (web + mock-api). Mocked states used Playwright network mocks.

Report pages show an "Export CSV" button in the toolbar.
[upload pr60-01-export-button-on-report-real.png]

The export dialog opens with format and date-range options, and after clicking Export the progress bar advances (mocked).
[upload pr60-02a-export-dialog-open-mocked.png]
[upload pr60-02b-export-progress-mocked.png]

When the export finishes the toast reads "Export ready. Your download will start shortly."
[upload pr60-03-export-complete-toast-real.png]

In the dark color scheme the dialog keeps readable contrast and its focus ring.
[upload pr60-10-export-dialog-dark-real.png]

Also passed without new screenshots: Esc closes the dialog and returns focus to Export CSV; the button is reachable by keyboard; the file is named `quarterly-revenue-2026-11-12.csv`; Export CSV is disabled on an empty report; Cancel sends `DELETE /api/v1/reports/:id/exports/:exportId` (mocked); the axe scan on the dialog is clean.
