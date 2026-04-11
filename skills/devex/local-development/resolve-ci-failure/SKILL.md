---
name: resolve-ci-failure
description: Fetch state of CI from GitHub, evaluate failures, and attempt to resolve. Use when CI checks have failed and need investigation or fixing.
allowed-tools: Bash(pnpm:*), Bash(git status*), Bash(git diff*), Bash(git log*), Bash(git branch*), Bash(gh pr checks*), Bash(gh run list*), Bash(gh run view*)
metadata:
  owner: scottnedderman-wk
  version: "1.0.0"
---

# CI Failure Resolver

Retrieve the current state of CI for the branch, analyze any failures, and attempt to resolve them automatically.

## Current Context

Current branch: {{git branch --show-current}}
Latest commit: {{git log -1 --oneline}}

Use `gh pr checks` or `gh run list --branch <branch>` to view CI status.

## Resolution Priority

1. **Quick wins first**: simple test fixes
2. **Verify locally**: Always confirm the issue reproduces before attempting fixes
3. **Avoid over-fixing**: Only fix what's actually failing in CI, don't refactor surrounding code
4. **Flaky tests**: If a test passes locally but failed in CI, re-run the CI step rather than modifying code

## Your Task

1. **Fetch CI Status**: Use GitHub CLI to get the current status of the latest workflow run for the branch:
   ```bash
   gh pr checks  # If this is a PR branch
   ```

2. **Analyze Failures**: If there are any failed checks, analyze the logs to determine the root cause:
    - Identify common failure patterns (e.g., linting errors, test failures, build issues)
    - Summarize the findings for each failure
    - If it seems possible that this PR caused the problem check that the failures are reproducible locally w/o re-running the whole step (filter down to the specific error)

3. **Attempt Resolutions**: Based on the analysis, attempt to resolve the failures:
    - If the failure is reproducible locally attempt to fix the underlying problem
    - If the failure is due to flaky tests, re-run the failing CI step via the GitHub CLI
    - If you cannot determine a resolution, document the findings for manual review

4. **After Resolution**:
    - If you made code changes, ask the user if they want you to commit them
    - If tests were flaky, inform the user that you've re-run the CI step
    - If unresolved, provide a clear summary of what's blocking and recommend manual investigation
