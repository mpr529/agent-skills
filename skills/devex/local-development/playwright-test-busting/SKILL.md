---
name: playwright-test-busting
description: >-
  Verify Playwright migration equivalence by introducing deliberate defects
  into application code and comparing old suite failures against new Playwright
  test failures. Use when the user has migrated functional tests from
  PuppeteerDart or CodeceptJS to Playwright and wants confidence that the new
  tests cover what the old tests covered. Also use when the user mentions
  "test busting", cross-suite equivalence checking, or wants to verify a
  Playwright migration before removing the old test suite. This skill verifies
  the migration, it does not perform it.
metadata:
  owner: wesleybalvanz-wf
  version: "1.0.0"
---

# Playwright Test Busting

Verify that migrated Playwright tests detect the same failures as the old test
suite by deliberately introducing defects into application code and comparing
results across both suites.

This skill does NOT convert test files. It verifies that a completed (or
partially completed) migration is equivalent.

## Prerequisites

The old test suite (PuppeteerDart or CodeceptJS) MUST still exist in the repo.
Test busting compares the old suite's failures against Playwright's failures —
if the old tests have been removed, there's nothing to compare against. If the
old tests are gone, tell the user: "Test busting needs the old test suite to
establish a baseline. Run this before removing the old tests."

## Workflow

### 1. Check for previous report

Look for `docs/playwright-test-busting-report.md`. If it exists, read it and
offer the user a choice:

- **Re-check gaps**: Re-run only the mutations that previously found gaps,
  to verify fixes
- **Fresh run**: Start from scratch with new target selection

If no previous report exists, proceed to step 2.

### 2. Detect mode

Ask the user: "Can you run both test suites locally, or do they run in CI?"

#### Local mode

Tests run on the user's machine. The skill executes test commands directly
and compares results in real time.

#### CI mode

Tests run in CI. The skill commits mutations to a branch, pushes, polls
Skynet for results, and builds the comparison from CI artifacts.

### 3. Find the old test suite

Auto-detect the source framework using the same markers as the migration
skill:

**PuppeteerDart markers:**
- `pubspec.yaml` with `puppeteer` or `puppeteer_dart` dependency
- Dart files importing `package:puppeteer/puppeteer.dart`

**CodeceptJS markers:**
- `codecept.conf.js` or `codecept.conf.ts`
- `package.json` with `codeceptjs` dependency

**Existing Playwright markers:**
- `playwright.config.ts` or `playwright.config.js`
- `package.json` with `@playwright/test` dependency

If both PuppeteerDart and CodeceptJS are detected, present what was found and
ask the user which old framework to compare against. One is likely a signal
test suite that's out of scope.

If no old test suite is found, stop — test busting requires the old tests.

If no Playwright tests are found, stop — there's nothing to compare against.

Confirm findings with the user before proceeding.

### 4. Extract locators from old tests

Parse the OLD test suite (not Playwright) to extract locators and selectors.
These define what the old tests interact with and become the basis for
mutation targets.

Look for:

**PuppeteerDart locators:**
- `page.waitForSelector('...')`
- `page.click('...')`
- `page.type('...', ...)`
- `page.querySelector('...')`
- `page.$('...')`
- CSS selectors, IDs, `data-testid` attributes in selector strings

**CodeceptJS locators:**
- `I.click('...')`
- `I.see('...')`
- `I.fillField('...')`
- `I.waitForElement('...')`
- CSS selectors, XPath, text matchers, `data-testid` attributes

Record which test files use which locators — this mapping is needed later to
predict which tests should fail for each mutation and to track expected
failures in the report.

### 5. Map locators to application source files

Search the application source code (NOT test directories) for the identifiers
extracted in step 4:

- `data-testid` values → find which components render them
- Element IDs → find where they're defined
- CSS class names → find where they're applied
- Button/label text → find where the text is rendered
- Role landmarks → find the components that define them

Present the mapping to the user: "I found these locators in your old tests
targeting these source files. These are the files I'll introduce defects into."

Let the user adjust — add files, remove files, or accept the list.

### 6. Pick mutation strategies

Present all four strategies and let the user select which to apply for this
session (default: all four):

1. **ID/locator rename** — Rename a `data-testid`, element ID, or CSS class
   that old tests target. Both suites should fail to find the element.

2. **Element removal** — Comment out or delete the JSX/HTML that renders a
   targeted element. Both suites should fail because the element doesn't
   exist.

3. **Text change** — Change visible text (button labels, headings, link text)
   that old tests match on. Tests using text-based locators should break.

4. **Handler break** — Comment out an `onClick`, `onSubmit`, or navigation
   handler on a targeted element. The element is still there but clicking it
   does nothing. Tests that verify behavior (not just presence) should fail.

### 7. Pick batching

**Default: Batch by file.** All mutations for a single source file are
introduced together, both suites run, results recorded, mutations rolled
back, then move to the next file.

**Local mode only: One at a time.** The user can opt into single-mutation
mode for finer-grained attribution. Useful for narrowing down a specific gap.

### 8. Mode-specific setup

#### CI mode setup

Ask the user: "Should I push one commit per file (cleaner attribution in the
report, but more CI runs) or all mutations in one commit (faster, but harder
to attribute failures to specific files)?" Explain the tradeoff.

Create a branch named `test-bust/<slug>-<short-id>` where the slug describes
the scope (e.g., `login-form`, `all-files`) and the short-id is a 4-character
random hex string.

Identify the Skynet job names by reading `.github/workflows/` files:
- Find jobs that run functional tests
- Match each job to a framework based on the commands in its steps
  (`dart test` or custom runner → PuppeteerDart, `npx codeceptjs run` →
  CodeceptJS, `pnpm playwright test` → Playwright)
- Construct `repo_name:job_name` identifiers
- Confirm with the user: "I found `repo:old-suite-job` and
  `repo:playwright-job`. Correct?"

#### Local mode setup

Auto-detect test commands and service dependencies:

1. **Check the Makefile** for targets related to running services, starting
   the app, or running tests
2. **Read the functional test GHA workflow** for Docker commands, service
   setup steps, and environment configuration that precedes test execution
3. **Check the README** in the functional test directory for setup
   instructions
4. **Propose the full sequence**: service startup → old suite command → stop →
   Playwright command, and confirm with the user
5. **Ensure headless mode** — before running any tests, verify both suites
   will run headless. The user should not see a browser window during test
   busting — only pass/fail results matter.
   - **Playwright**: Headless by default. Verify the proposed command does
     not include `--headed`. If `playwright.config.ts` sets
     `headless: false`, override with env var or note the issue to the user.
   - **CodeceptJS**: Headless by default (`show: false`). Check
     `codecept.conf.js` helpers config for `show: true` and if found, add
     `--override '{"helpers":{"Puppeteer":{"show":false}}}'` to the command.
   - **PuppeteerDart**: No CLI flag — headless is set in Dart code at
     `puppeteer.launch()`. Search the test files for the `launch(` call and
     check the `headless` parameter. If it reads from an env var (e.g.,
     `HEADLESS`), include that env var in the proposed command. If hardcoded
     to `false`, warn the user that the launch call needs `headless: true`
     for test busting.

### 9. Execute mutations and run tests

#### Local mode execution

For each source file in the mutation target list:

1. Introduce all selected mutations for this file
2. Run the old test suite
3. Record which tests failed and classify each failure (see failure
   categories below)
4. Run the Playwright test suite
5. Record which tests failed and classify each failure
6. Roll back mutations with `git checkout <file>`
7. Build the comparison for this file
8. Move to the next file

If the user opted for one-at-a-time mode, introduce a single mutation instead
of all mutations for the file.

After all files are processed (or after each file, in iterative mode),
display the comparison report and stay in the conversation. If the user fixes
Playwright tests, they can say "re-check" to re-run mutations that found
gaps without restarting.

#### CI mode execution

1. Introduce mutations (per the batching choice — one commit per file or all
   at once)
2. Commit and push to the `test-bust/` branch
3. Poll Skynet for both jobs to complete using `list_runs` or
   `get_results_overview` for the commit
4. Once complete, fetch the JUnit XML artifacts from both jobs using
   `get_suite_artifacts` and `get_artifact_content`
5. Parse the XML files, classify failures, and build the comparison report
6. If batched by file (one commit per file): roll back the current file's
   mutations, introduce the next file's mutations, commit, push, repeat
7. If all at once: one push, one wait, one report

If Skynet results can't be fetched, fall back to asking the user to paste
the test output from both suites.

After all results are collected, display the comparison report. The user can
fix gaps in their Playwright tests and request a re-check — the skill
re-runs only the mutations that found gaps.

### 10. Failure classification

Parse test output (JUnit XML preferred, raw output as fallback) and classify
each failure into a category:

- **Element not found** — locator/selector didn't match anything
- **Element not interactable** — element exists but can't be clicked or typed
  into
- **Assertion mismatch** — element was found but text/state/value was wrong
- **Action no effect** — click/submit happened but expected outcome didn't
  occur
- **Timeout** — waited for a condition that was never met
- **Navigation failure** — page didn't load or URL was wrong

Use close-enough matching when comparing categories across suites. Some
cross-framework equivalences:

- Element not found (old suite) ≈ Timeout (Playwright) — Playwright's
  auto-wait locators turn missing elements into timeouts
- Timeout (old suite) ≈ Timeout (Playwright)
- Element not found ≈ Element not interactable — similar root cause

Flag close-enough matches as **likely equivalent** so the user can verify.

### 11. Comparison report

Build a per-file table comparing old suite results against Playwright
results. Always produce the mutation manifest (what was changed and what
should fail) regardless of whether results are available yet.

#### Report structure

```markdown
# Test Busting Report

## Repo: [repo name]
## Date: [date]
## Mode: [local/CI]
## Strategies: [list of selected strategies]
## Old suite: [framework] ([Skynet job name if CI])
## New suite: Playwright ([Skynet job name if CI])

## File: src/components/LoginForm.tsx

| Mutation | Strategy | Expected Tests | Old Suite | Old Reason | Playwright | PW Reason | Status |
|----------|----------|----------------|-----------|------------|------------|-----------|--------|
| `data-testid="login-btn"` renamed | ID rename | login.test.dart:testLogin | 1 failed | Element not found | 1 failed | Timeout | ✅ Likely equivalent |
| Submit button removed | Element removal | login.test.dart:testSubmit | 1 failed | Element not found | 1 failed | Element not found | ✅ Equivalent |
| "Sign In" → "BUSTED" | Text change | login.test.dart:testLabel | 1 failed | Assertion mismatch | 0 failed | — | ⚠️ Gap |
| onSubmit handler removed | Handler break | login.test.dart:testSubmit | 1 failed | Action no effect | 0 failed | — | ⚠️ Gap |

### Suggested fixes

- **"Sign In" text change gap**: `login.spec.ts` navigates to the login page
  but does not assert the "Sign In" label text. Consider adding:
  `await expect(page.getByRole('button', { name: 'Sign In' })).toBeVisible()`
- **onSubmit handler break gap**: `login.spec.ts` clicks the submit button
  but does not verify the form submission result. Consider adding an
  assertion after the click that checks for a success indicator or
  navigation.

## Summary

- **Equivalent**: 1/4 — both suites failed with the same failure category
- **Likely equivalent**: 1/4 — both suites failed with related categories
  (review recommended)
- **Gaps**: 2/4 — old suite caught it, Playwright did not
- **Unexpected**: 0 — Playwright caught something old suite didn't
- **Undetected**: 0 — neither suite caught the mutation

## Decisions

- Mode: [local/CI]
- Batching: [by file / one at a time / all at once]
- Strategies selected: [list]
- CI branch: [branch name, if CI mode]
- Skynet jobs: [old:job, new:job, if CI mode]
```

#### Status definitions

- **Equivalent** — both suites failed with the same failure category
- **Likely equivalent** — both suites failed with related but different
  categories. Flagged for user review.
- **Gap** — old suite failed, Playwright did not. The important finding.
  Includes a suggested fix.
- **Mismatch** — both suites failed but for unrelated reasons. Flagged for
  user review.
- **Unexpected** — Playwright failed, old suite did not. Interesting but not
  a coverage problem.
- **Undetected** — neither suite failed. The mutation wasn't effective — the
  code may not be exercised by either suite.

### 12. Persist and offer re-run

Display the report in the conversation. Then offer to write it to
`docs/playwright-test-busting-report.md`. Do NOT commit the report file
without explicitly asking the user — they may want it for local reference
only and not checked into the repo.

Stay in the conversation for iterative re-checks. If the user fixes
Playwright tests and says "re-check" or "re-run":

1. Re-run only the mutations that previously found gaps or mismatches
2. Update the report with new results
3. Display the updated comparison

On a subsequent invocation of the skill, if a previous report file exists,
offer to re-check just the gaps from that report or start a fresh run.

### 13. Clean up (CI mode)

After the user is satisfied with the results, offer to delete the
`test-bust/` branch. Don't delete it automatically — the user may want to
keep it for reference or share it with teammates.
