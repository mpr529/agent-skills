## Purpose

[FEF-1530](https://jira.example.com/browse/FEF-1530): backfill tests for `formatRelativeDate` in `@acme/date-utils` and document the package. Tests and docs only; there is no change to runtime behavior.

- **Tests** (`packages/date-utils/src/formatRelativeDate.test.ts`): new cases for a time later on the same day (`Today`), future dates (`In 3 days`), a leap day (Feb 29, 2028 compared with Mar 1, 2028 gives `Yesterday`), an invalid `Date` (`''`), and `undefined` (`''`).
- **Docs** (`packages/date-utils/README.md`): new `formatRelativeDate(date, now?)` section with a table of what each input returns, plus a note that all comparisons use the user's local time zone.

## QA Steps

1. Check out `FEF-1530-date-format-tests` and run `pnpm install`.
2. Run `pnpm --filter @acme/date-utils test` and confirm that all `formatRelativeDate` tests pass, including the five new ones.
3. Read the new section in `packages/date-utils/README.md` and confirm the table matches what `formatRelativeDate` returns.
