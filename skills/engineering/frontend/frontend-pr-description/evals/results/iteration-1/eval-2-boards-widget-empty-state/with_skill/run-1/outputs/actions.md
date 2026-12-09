## Command

```bash
gh pr edit 318 --repo acme/workspace-frontend --body-file pr-description.md
```

## Notes

- No `.github/PULL_REQUEST_TEMPLATE.md` exists, so I used the skill's default Purpose / QA Steps template. PR #318 is already open, so it gets updated with `gh pr edit`, not created.
- Built the Purpose and QA Steps from the FEF-1502 acceptance criteria and the `BoardsWidget.tsx` diff (empty state, error state with retry, heading rename). The new unit test file is left out on purpose.
- Checked `HomePage.tsx` for an access gate: `BoardsWidget` renders for everyone (only `ReportsWidget` is behind `reports:view`), so the QA steps have no access setup.
- Unsure about the endpoint name for the dashboards request, so the failure step tells QA to block it in browser dev tools rather than naming a URL. QA may have a better way to force the failure in their environment.
