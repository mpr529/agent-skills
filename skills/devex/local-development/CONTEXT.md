# Playwright Migration Pipeline

A set of Claude Code skills that guide Workiva teams through migrating functional tests from PuppeteerDart or CodeceptJS to Playwright.

## Language

### Skills

**Planning skill**:
The skill that interviews the user about their repo, audits the existing test suite, and produces a scoped migration plan with recommended PR breakdown and ordering.
_Avoid_: Scoping skill, assessment skill

**Migration skill**:
The skill that performs mechanical file-by-file conversion of test code from the source framework to Playwright.
_Avoid_: Conversion skill, translator

**Test busting skill**:
A skill that deliberately introduces known defects into application code, then runs both the old test suite and the new Playwright tests to verify they detect the same failures. A mutation-testing-flavored confidence check that the new tests cover what the old tests covered.
_Avoid_: Test breaking, mutation testing (too broad — this is specifically about cross-suite equivalence, not general mutation coverage)

### Planning concepts

**Utility gap**:
A shared test utility that the repo depends on in the old framework but has no Playwright equivalent published on quality.workiva.dev yet. Utility gaps are blockers — they must be filled before migration can proceed in the repo that needs them.
_Avoid_: Missing package, dependency gap

**External dependencies**:
`@workiva/*-test` packages from other repos that this repo consumes. The utility inventory compares these against what Playwright equivalents exist on quality.workiva.dev. Missing equivalents are utility gaps — blockers for migration.
_Avoid_: Third-party deps (these are internal Workiva packages)

**Internal helpers**:
Page objects, helper functions, and shared utilities that live inside this repo and are imported by its own tests. The planning interview asks whether to migrate these first (as their own PR) before migrating the test files that depend on them.
_Avoid_: Local utilities

**Published exports**:
When this repo publishes a `@workiva/*-test` package that other repos consume. Migrating these has downstream impact — other repos may depend on the old API.
_Avoid_: Shared package

**Utility inventory**:
The comparison of a repo's external dependencies against what Playwright equivalents exist on quality.workiva.dev. The output is a list of covered utilities and a list of utility gaps (blockers).
_Avoid_: Dependency check

**Migration plan**:
A markdown file written to the repo (e.g. `docs/playwright-migration-plan.md`) containing the ordered PR breakdown, utility gaps as blockers, and a recommendation on test busting. After writing the plan file, the skill offers to create Jira tickets from it.
_Avoid_: Migration doc, runbook

**Informed interview**:
The planning skill's interaction pattern. The skill runs a deep audit first so it understands the repo's test landscape, then walks the user through every planning decision one question at a time — offering recommendations backed by audit findings but never deciding unilaterally. The plan is co-created.
_Avoid_: Auto-plan, draft-and-approve

**Wave**:
A phase of migration work grouped by blocker status. Wave 1 migrates tests that are unblocked — they have no utility gaps preventing migration. Subsequent waves migrate tests as their blocking utility gaps are filled. Within each wave, any PR breakdown strategy (by feature area, by file, etc.) can apply.
_Avoid_: Phase (too generic), sprint (implies time-boxing)

**Blocker-to-test tracing**:
The step that maps each utility gap to the specific tests it blocks, producing a raw count. This mapping drives wave planning — a gap that blocks 5 tests is different from one that blocks 64. Performed after building the utility inventory by searching test files for imports or usage of the missing utility.
_Avoid_: Dependency analysis (too broad), impact analysis

### Test busting concepts

**Mutation strategy**:
A specific type of defect the test busting skill introduces into application code. Four strategies exist: ID/locator rename, element removal, text change, and handler break. The user selects which strategies to apply per session.
_Avoid_: Mutation type, defect type

**Mutation manifest**:
The table the test busting skill produces showing every mutation it introduced — which file, which element, which strategy, and which old tests are expected to fail. Produced before test results are available and included in the final report.
_Avoid_: Mutation log, change list

**Coverage gap**:
A mutation caught by the old test suite but not by the Playwright tests. The primary finding the test busting skill is designed to surface. Each gap includes a suggested fix.
_Avoid_: Missing coverage (too vague), test gap

**Failure category**:
A classification of why a test failed: element not found, element not interactable, assertion mismatch, action no effect, timeout, or navigation failure. Used to compare failures across frameworks with close-enough matching.
_Avoid_: Error type, failure reason

**Close-enough matching**:
When comparing failure categories across frameworks, some categories are treated as equivalent even though they differ. For example, "element not found" in PuppeteerDart maps to "timeout" in Playwright because Playwright's auto-wait locators convert missing elements into timeouts. Close-enough matches are flagged as "likely equivalent" for user review.
_Avoid_: Fuzzy matching

**Test busting report**:
A markdown file written to `docs/playwright-test-busting-report.md` containing per-file comparison tables, failure classifications, gap analysis with suggested fixes, and a summary. Serves as persistent state between test busting sessions — a subsequent invocation can re-check only the gaps from a previous report.
_Avoid_: Equivalence report, coverage report

### Source frameworks

**PuppeteerDart**:
A Dart port of Puppeteer that controls browsers via Chrome DevTools Protocol. Tests are plain Dart scripts managing browser lifecycle manually. The Dart side of the `puppeteer-platform` package.
_Avoid_: Puppeteer (ambiguous with the JS library)

**CodeceptJS**:
A BDD-style JS test framework using a global `I` actor object. The JS side of the `puppeteer-platform` package wraps it with Workiva-specific helpers.
_Avoid_: Codecept (missing the JS suffix risks confusion)

**puppeteer-platform**:
A dual JS+Dart utility package. The JS side provides CodeceptJS helpers (recording, logging, editor, mouse, performance, New Relic). The Dart side provides page setup (WPage), element/button/dropdown/dialog/text-input utils, data grid helpers, PDF comparison, and reporting.
_Avoid_: puppeteer package (ambiguous)
