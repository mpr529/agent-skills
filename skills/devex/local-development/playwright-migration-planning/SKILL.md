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
plan, use `/fetch-quality-docs` to pull the migration guides from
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

Use `/fetch-quality-docs` to pull the migration documentation from
quality.workiva.dev. This is a hard requirement — the build artifact
contains generated content (especially utility documentation) that does not
exist in the raw repo source. If the skill isn't available, stop and tell
the user: "The `/fetch-quality-docs` skill is required for migration
planning. Set it up before continuing."

Fetch and read these docs:

1. **Migration guide** — `playwright/migrate-from-puppeteer-dart.md` for
   PuppeteerDart repos, `playwright/migrate-from-codeceptjs.md` for
   CodeceptJS repos. Both if both frameworks are present. Extract the API
   mapping table — this drives the utility inventory cross-reference.

2. **Shared utilities** — `playwright/utilities/test-utilities.md`. Extract
   the list of utilities in `@workiva/playwright-utils` and any other
   published packages. Used to categorize what's already covered.

3. **Test utility packages** — `playwright/test-utility.md`. Extract
   package naming conventions, the `playwright-utilities` keyword, and
   publishing structure. Needed to recognize whether this repo already
   publishes a test utility package and to understand the shape of a new
   package if the plan calls for creating one to fill a utility gap.

4. **Webkit in CI** — the webkit in CI guide. Extract the CI setup steps
   for running Playwright tests in CI. Used in the CI setup section of the
   plan.

#### Build the utility inventory

Cross-reference the migration guide's API mapping table against the repo's
actual dependencies to build the inventory. Only include utilities the repo
actually uses — don't list every entry from the mapping table.

- PuppeteerDart repos: check `pubspec.yaml` for each utility in the table
- CodeceptJS repos: check `package.json` for each utility in the table
- Drop entries with zero hits in the repo's dependency files

Then categorize each utility that the repo does use:
- **Covered by Playwright built-in** — no custom code needed
- **Covered by @workiva/playwright-utils** — already available
- **Covered by existing @workiva/*-test package** — already migrated
- **Utility gap** — no Playwright equivalent exists yet; this is a blocker

#### Trace blockers to tests

For each utility gap, search the test files for imports or usage of the
missing utility. Count the raw number of tests that depend on it. This
mapping is critical — it determines how many tests are blocked and drives
the wave-based migration strategy.

Example: "64 of 76 tests import `w_outline_test`, which has no Playwright
equivalent → 64 tests are blocked until that gap is filled."

### 3. Informed interview

Interview the user relentlessly about every aspect of the migration until
you reach a shared understanding. Walk down each branch of the design tree,
resolving dependencies between decisions one by one. For each question,
share what the audit found and offer your recommended answer.

Ask one question at a time by default. If the audit already answers a
question, present your finding and confirm rather than asking from scratch.
Closely related decisions can be bundled into a single question when one
naturally flows from the other — use judgment rather than forcing separation
when the user's answer to one question directly determines the next.

#### Topics to resolve

Walk down each branch of the design tree in dependency order. Earlier
decisions gate later ones. Every topic below must be reached — don't skip
any.

**What are we migrating?**
Start by presenting what the audit found — frameworks detected, where they
live, how many test files and test cases. If Playwright is already partially
set up, note what's done and what remains. Confirm the user agrees with the
scope. If they say "actually, ignore those tests" or "there are more tests
in another repo," adjust before continuing.

**What's blocking us and what depends on what?**
Present everything the user needs to understand the dependency landscape in
one topic:

- **Utility inventory**: Walk through what's already covered by Playwright
  built-ins, @workiva/playwright-utils, and existing @workiva/*-test
  packages. Then present the utility gaps. Resolve whether each gap is a
  true blocker or can be worked around.
- **Blocker-to-test counts**: For each utility gap, present how many tests
  are blocked by it (from the tracing step). This is the critical data
  point that drives wave planning.
- **Internal helpers**: If the repo has shared helpers across tests, discuss
  whether to migrate those first as their own PR.
- **Published exports and downstream consumers**: If the repo publishes a
  `@workiva/*-test` package, search GitHub for the package name in other
  repos' dependency files (`pubspec.yaml` or `package.json`) to discover
  consumers. Present what you found and ask the user how downstream
  consumers affect the migration and cleanup plan — e.g., whether the old
  API needs to stay until consumers migrate, or whether consumers should
  migrate first.
- **Cross-area dependencies**: Surface any tests in one feature area that
  depend heavily on helpers from another.

**How do we break up the work?**
Discuss the PR breakdown strategy. Work with the user to decide how much
they want to break things down — don't assume a granularity. Present
options with a recommendation:

- **By feature area** — recommended for small/medium suites (< 30 files).
  List the feature areas from the audit with file counts.
- **By file** — one PR per test file or small batch.
- **By dependency layer** — utilities first, independent tests, then tests
  with complex shared state. Recommended for large suites (30+ files).
- **By wave** — when any tests are blocked by utility gaps, recommend
  splitting into waves. Wave 1 migrates unblocked tests. Subsequent waves
  migrate tests as their blocking utility gaps are filled. Within each
  wave, any of the other strategies can apply.
- **Custom** — the user defines groupings.

Once a strategy is chosen, walk through the proposed ordering. Surface
cross-area dependency warnings: "tests in [area A] heavily depend on helpers
from [area B] — you may want to migrate B first or group them together."
Keep going until the user agrees with both the groupings and the order.

**How do we set up CI?**
Ask whether this repo already has a Playwright CI workflow or needs one
created. Reference the webkit in CI guide from the fetched quality docs for
setup steps. Include CI setup as a step in the migration sequence — tests
should run in CI from the first batch of migrated tests.

**How do we verify the migration?**
Actively recommend test busting: "I recommend using `/playwright-test-busting`
to verify equivalence before opening each migration PR. It introduces
deliberate defects into the application code, then runs both the old test
suite and the new Playwright tests to verify they detect the same failures.
If it finds gaps, you fix them before the PR goes up."

If the user agrees, walk through each PR in the plan and ask whether they
want test busting before opening that PR. Some PRs may be trivial enough
to skip. Record the decision per PR in the plan.

**Does the plan look right?**
Present the complete plan in the conversation before writing it to a file.
Walk through it section by section. If the user wants changes, make them and
present again. Don't write the file until the user confirms.

### 4. Write the migration plan

Check whether the repo has an existing `docs/` or `documentation/`
directory. Use whichever exists. If neither exists, or both exist, ask the
user where they want the plan written. Write the plan to
`<docs-dir>/playwright-migration-plan.md`. Do NOT commit the plan file
without explicitly asking the user — they may want it for local reference
only and not checked into the repo.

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

[Ordered list of PRs agreed on during the interview. Each entry includes
the PR scope, files involved, dependencies, and whether to test-bust
before opening. Format:

### Wave N — [description]
PR N: [description] ([N] files[, depends on [blocker]])
  - Test bust: [yes/no]

Example:

### Wave 1 — unblocked tests
PR 1: CI setup — add Playwright CI workflow (webkit in CI guide)
  - Test bust: no
PR 2: Login tests + login page object (3 files)
  - Test bust: yes
PR 3: Reports tests (2 files)
  - Test bust: no

### Wave 2 — after w_outline_test gap is filled
PR 4: Data grid tests (5 files, depend on w_outline_test)
  - Test bust: yes
PR 5: Cleanup — remove old framework deps, old test files, old CI steps
  - Test bust: no]

## Decisions made

[Record of each decision from the interview and the rationale]
```

### 5. Offer Jira tickets

After the plan file is written:
"The plan is saved. Want me to create Jira tickets for the migration work?"

If yes, ask which Jira project key to use. Then ask how the user wants
tickets structured — options:
- **One ticket per PR** — matches the plan's PR breakdown directly
- **Grouped tickets** — e.g., one ticket per wave or per feature area
- **Epic with sub-tasks** — one epic for the migration, sub-tasks for
  individual PRs

Use batch-creation when there are many tickets. For each ticket:
- Title: the PR description from the plan
- Description: files involved, dependencies, and notes from the plan
- Link tickets in dependency order
