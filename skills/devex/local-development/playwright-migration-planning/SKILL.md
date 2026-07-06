---
name: playwright-migration-planning
description: >-
  Plan a migration from PuppeteerDart or CodeceptJS to Playwright at Workiva.
  Use when the user wants to scope a Playwright migration, plan how to break
  migration work into PRs, assess what shared utilities are missing before
  migrating, or asks about migrating functional tests to Playwright and needs
  a plan before starting. Also use when the user has a repo with puppeteer_dart
  or CodeceptJS tests and wants to understand the migration effort before
  converting anything. This skill plans the work, it does not convert test
  files.
metadata:
  owner: wesleybalvanz-wf
  version: "1.0.0"
---

# Playwright Migration Planning

Plan a migration from PuppeteerDart or CodeceptJS to Playwright following
Workiva conventions. This skill produces a co-created migration plan through
an informed interview — audit the repo first so you understand what you're
talking about, then walk through every planning decision with the user.

This skill does NOT convert test files. It produces a plan. To execute the
plan, use `fetch-quality-docs` to pull the migration guides from
quality.workiva.dev — they contain API mapping tables, worked examples, and
Workiva-specific conventions for converting test files.

## Workflow

### 1. Deep audit

Scan the repo to build a complete picture of the test landscape before asking
the user anything. You need to understand the repo to have an informed
conversation about it.

#### Find the test directories

Check these locations first:

- `functional_tests`
- `test/functional/`
- `test/`
- `tests/`
- `e2e/`

If nothing is found in common locations, scan the full repo from the root as
a fallback.

#### Detect frameworks

Look for all frameworks present — the repo may have a mix:

**PuppeteerDart markers:**
- `pubspec.yaml` with `puppeteer` or `puppeteer_dart` dependency
- Dart files importing `package:puppeteer/puppeteer.dart`
- `page.goto(...)`, `page.click(...)`, `page.waitForSelector(...)` patterns

**CodeceptJS markers:**
- `codecept.conf.js` or `codecept.conf.ts`
- `package.json` with `codeceptjs` dependency
- `Scenario()`, `Feature()`, `I.click()`, `I.see()` patterns

**Existing Playwright markers:**
- `playwright.config.ts` or `playwright.config.js`
- `package.json` with `@playwright/test` dependency
- `.spec.ts` files importing from `@playwright/test`

Record what you find and where. A repo might have PuppeteerDart in
`test/functional/` AND a partially-started Playwright setup in
`test/playwright/`. The plan needs to account for all of it.

#### Count and categorize

For each framework detected:
- Count test files
- Count test cases (`test(`, `group(`, `Scenario(`, `Feature(`, `test.describe(`)
- List the directories containing tests

#### Map feature areas

Use directory structure as the primary signal for grouping tests into feature
areas. If tests live in subdirectories (`tests/login/`, `tests/data-grid/`),
each subdirectory is a feature area. If tests are flat, cluster by file name
prefix.

Also trace the import graph. If a test file in the `login/` directory heavily
imports from the data-grid page object, flag that as a cross-area dependency —
this becomes a warning during the interview.

#### Catalog internal helpers

Find page objects, helper classes, and shared utilities inside the repo:
- Dart: classes extending or wrapping page interactions, files in `helpers/`,
  `pages/`, `utils/` directories
- CodeceptJS: `steps_file.js`, files in `pages/`, custom helpers registered
  in `codecept.conf.js`

Note which test files import which helpers — this is the internal dependency
graph.

#### Identify external dependencies

Find `@workiva/*-test` packages and other shared test utilities the repo
consumes:
- Dart: check `pubspec.yaml` for test dependencies from other Workiva packages
- JS: check `package.json` for `@workiva/*` scoped packages used in tests

Also check for `puppeteer-platform` usage — catalog which specific utilities
from it are used (recording, logging, editor helpers, mouse utils, WPage,
dropdowns, data grid, PDF comparison, etc.).

#### Check for published exports

Determine if this repo publishes test utilities other repos consume:
- `package.json` with a `@workiva/*-test` name and `playwright-utilities`
  keyword
- Dart packages with `_test` or `_automator` suffixes that are published
- `src/` directory with an `index.ts` exporting page objects

### 2. Fetch the migration guides

Now that you know which frameworks are present, use the `fetch-quality-docs`
skill to pull only the relevant migration documentation from
quality.workiva.dev:

- PuppeteerDart: `playwright/migrate-from-puppeteer-dart.md`
- CodeceptJS: `playwright/migrate-from-codeceptjs.md`
- Both frameworks present? Fetch both.

Also fetch these regardless of framework:
- Shared utilities: `playwright/utilities/test-utilities.md`
- Test utility packages: `playwright/test-utility.md`

#### Build the utility inventory

Compare the external dependencies and puppeteer-platform utilities the repo
uses (from the audit) against what Playwright equivalents exist on
quality.workiva.dev (from the docs just fetched).

Categorize each utility as:
- **Covered by Playwright built-in** — no custom code needed
- **Covered by @workiva/playwright-utils** — already available
- **Covered by existing @workiva/*-test package** — already migrated
- **Utility gap** — no Playwright equivalent exists yet; this is a blocker

### 3. Informed interview

Interview the user relentlessly about every aspect of the migration until
you reach a shared understanding. Walk down each branch of the design tree, resolving
dependencies between decisions one by one. For each question, share what
the audit found and offer your recommended answer.

Ask one question at a time. If the audit already answers a question, present
your finding and confirm rather than asking from scratch.

#### Topics to resolve

Walk down each branch of the design tree in dependency order. Earlier
decisions gate later ones.

**What are we migrating?**
Start by presenting what the audit found — frameworks detected, where they
live, how many test files and test cases. If Playwright is already partially
set up, note what's done and what remains. Confirm the user agrees with the
scope. If they say "actually, ignore those tests" or "there are more tests
in another repo," adjust before continuing.

**What's blocking us?**
Present the utility inventory. Walk through what's already covered by
Playwright built-ins, @workiva/playwright-utils, and existing @workiva/*-test
packages. Then present the utility gaps — things with no Playwright
equivalent yet. These are blockers. Resolve whether each gap is a true
blocker or can be worked around. If the user thinks something can be
handled differently, understand how.

**What depends on what?**
If the repo has internal helpers shared across tests, discuss whether to
migrate those first. If the repo publishes utilities other repos consume,
discuss the downstream impact and whether that's its own PR. Surface any
cross-area dependencies the import graph revealed — tests in one feature
area that depend heavily on helpers from another.

**How do we break up the work?**
Discuss the PR breakdown. Present options with a recommendation based on
suite size:
- **By feature area** — recommended for small/medium suites (< 30 files).
  List the feature areas from the audit with file counts.
- **By file** — one PR per test file or small batch.
- **By dependency layer** — utilities first, independent tests, then tests
  with complex shared state. Recommended for large suites (30+ files).
- **Custom** — the user defines groupings.

Once a strategy is chosen, walk through the proposed ordering. Surface
cross-area dependency warnings: "tests in [area A] heavily depend on helpers
from [area B] — you may want to migrate B first or group them together."
Keep going until the user agrees with both the groupings and the order.

**How do we verify the migration?**
Ask whether the user wants a test busting step in the plan. Explain what it
does: the test busting skill introduces deliberate defects into the
application code, then runs both the old test suite and the new Playwright
tests to verify they detect the same failures. It's a confidence check that
the new tests cover what the old tests covered. If yes, discuss which feature
areas or test files to test-bust and when in the sequence.

**Does the plan look right?**
Present the complete plan in the conversation before writing it to a file.
Walk through it section by section. If the user wants changes, make them and
present again. Don't write the file until the user confirms.

### 4. Write the migration plan


Write the plan to `docs/playwright-migration-plan.md`. Create `docs/` if it
doesn't exist. Do NOT commit the plan file without explicitly asking the
user — they may want it for local reference only and not checked into the
repo.

#### Plan structure

```markdown
# Playwright Migration Plan

## Source: [framework(s)]
## Repo: [repo name]
## Date: [date]

## Current state

[Summary of what was found in the audit — frameworks, test counts, feature
areas, existing Playwright setup if any]

## Utility inventory

### Covered
[List of utilities with Playwright equivalents]

### Gaps (blockers)
[List of utility gaps that must be filled before migration]

## Migration sequence

[Ordered list of steps agreed on during the interview. Just the sequence
and groupings — no prescribed PR boundaries. Example:

1. Login tests + login page object (3 files)
2. Data grid tests (5 files)
3. Reports tests (2 files)
4. Cleanup: remove old framework deps, old test files, old CI steps
5. Test busting: verify equivalence on login and data grid areas]

## Decisions made

[Record of each decision from the interview and the rationale]
```

### 5. Offer Jira tickets

After the plan file is written:
"The plan is saved to `docs/playwright-migration-plan.md`. Want me to create
Jira tickets for each PR in the plan?"

If yes, ask which Jira project key to use. Then create one ticket per PR with:
- Title: the PR description from the plan
- Description: files involved, dependencies, and notes from the plan
- Link tickets in dependency order
