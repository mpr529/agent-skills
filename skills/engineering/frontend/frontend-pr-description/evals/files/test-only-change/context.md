# Branch context

Repository: `acme/workspace-frontend` (pnpm monorepo, React + TypeScript)
Template location in the repo: `.github/PULL_REQUEST_TEMPLATE.md`, which contains:

```markdown
## Purpose

## QA Steps

1.
```

Branch: `FEF-1530-date-format-tests`
Base: `master`
No pull request is open for this branch yet.

## Commits

```
5f6a7b8 FEF-1530 cover formatRelativeDate edge cases
2c3d4e5 FEF-1530 document date utils in package README
```

## Ticket FEF-1530: Backfill tests for date utilities

`formatRelativeDate` has no coverage for future dates, leap days, or invalid input.
Add tests and document the utilities. No behavior change.
