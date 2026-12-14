## QA

Tested #62 head `7c2e9a4` on a local dev server (web + mock-api). Mocked states used Playwright network mocks. The video walks through every scenario, with its setup, real or mocked data, and result annotated on screen.

[upload pr62-qa-walkthrough.mp4]

| Time | Scenario | Result |
|---|---|---|
| 0:06 | 1. Export CSV button on a report | ✅ |
| 0:15 | 2. Export shows progress (mocked) | ✅ |
| 0:31 | 3. Export already running (mocked) | ✅ |
| 0:38 | 4. Export completes (mocked) | ✅ |

Download file naming is covered by `ExportDialog.test.tsx`.
