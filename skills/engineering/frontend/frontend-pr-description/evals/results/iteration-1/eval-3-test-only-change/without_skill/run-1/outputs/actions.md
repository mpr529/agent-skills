# Actions

```bash
gh pr create \
  --repo acme/workspace-frontend \
  --base master \
  --head FEF-1530-date-format-tests \
  --title "FEF-1530: Backfill tests for date utilities" \
  --body-file pr-description.md
```

## Notes

- Read `diff.patch` and `context.md`, and filled in the repo template (`## Purpose`, `## QA Steps`) from the diff, the two commits, and the ticket.
- No PR exists for this branch yet, so the command is `gh pr create` rather than `gh pr edit`.
- I didn't run the tests (there's no checkout), so the QA steps say what to check rather than claiming the tests pass. I assumed the package's test script is named `test`.
- The Jira link uses a placeholder host (`jira.example.com`), because the real Jira base URL isn't in the inputs.
- The README documents `In N days` for up to 6 days ahead and a localized short date for anything older or further ahead. The tests only cover the 3-day case, and nothing tests the localized date. The README describes more than the tests prove; I didn't mention this in the PR body.
