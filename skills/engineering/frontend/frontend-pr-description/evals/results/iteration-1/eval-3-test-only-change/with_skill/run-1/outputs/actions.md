# Actions

```bash
gh pr create --base master --head FEF-1530-date-format-tests \
  --title "FEF-1530 Backfill tests and docs for date utilities" \
  --body-file pr-description.md
```

- Read the diff: it touches only `formatRelativeDate.test.ts` and the `@acme/date-utils` README; no source files change, matching the ticket's "No behavior change".
- Classified it as a test-only/docs-only change, so Purpose states that plainly and "CI passing" is the sole QA step, per the skill.
- Filled the repo template from `.github/PULL_REQUEST_TEMPLATE.md` (Purpose, QA Steps) as given in context.md.
- No PR exists yet, so `gh pr create` rather than `gh pr edit`.
- Unsure: the Jira base URL is unknown, so the ticket link uses a `jira.example.com` placeholder; swap in the real host or use the plain key.
