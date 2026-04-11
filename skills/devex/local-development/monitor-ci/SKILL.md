---
name: monitor-ci
description: Monitor CI status and automatically resolve failures as they occur. Use when the user wants to watch CI and fix issues as they appear.
allowed-tools: Bash(pnpm:*), Bash(git status*), Bash(git diff*), Bash(git log*), Bash(git branch*), Bash(gh pr checks*), Bash(gh run list*), Bash(gh run view*), Bash(gh run rerun*), Bash(sleep:*)
metadata:
  owner: scottnedderman-wk
  version: "1.0.0"
---

# CI Monitor & Auto-Resolver

Continuously monitor CI status for the current branch and automatically attempt to resolve failures as they occur.

## Current Context

Current branch: {{git branch --show-current}}
Latest commit: {{git log -1 --oneline}}

## Monitoring Behavior

Poll CI status every 60 seconds until:
1. All checks pass (success state)
2. A failure is detected (trigger resolution)
3. User interrupts monitoring

Use `gh pr checks` or `gh run list --branch <branch>` to check status.

## Status Interpretation

- **pending/queued/in_progress**: Continue polling
- **success**: Report success and exit
- **failure/error**: Trigger failure resolution workflow
- **skipped**: Ignore (not a failure)
- **Skynet**: Ignore (meta-check that monitors other checks)
- **codecov**: Ignore (inform user but do not attempt to resolve - coverage is managed separately)

## Monitoring Loop

1. **Check CI Status**:
   ```bash
   gh pr checks --watch=false
   ```

2. **Evaluate Results**:
   - If all checks pass: Report success and ask if user wants to continue monitoring
   - If any checks are still running: Wait 60 seconds and re-check
   - If any checks failed: Proceed to failure resolution
   - If only codecov checks failed: Inform user of coverage status but treat as passing (do not attempt resolution)

3. **On Failure - Resolution Workflow**:

   a. **Analyze the failure**:
      - Fetch logs for failed checks: `gh run view <run-id> --log-failed`
      - Identify failure patterns (lint errors, test failures, build issues)
      - Check if failure is reproducible locally before attempting fixes

   b. **Resolution Priority**:
      - Quick wins first: run the project's lint autofix command (check `package.json` scripts for `lint:fix`, `format`, or similar)
      - Simple test fixes: obvious assertion failures, null checks
      - Flaky tests: re-run CI if test passes locally

   c. **Attempt Resolution**:
      - If reproducible locally: fix the issue
      - If flaky (passes locally): re-run the failed job via `gh run rerun <run-id> --failed`
      - If unclear: document findings and ask user for guidance

   d. **After Fix**:
      - If code changes made: commit and push (ask user first)
      - Resume monitoring loop to verify the fix

4. **Avoid Over-Fixing**:
   - Only fix what's actually failing in CI
   - Don't refactor surrounding code
   - Don't add "improvements" beyond the failure

## Exit Conditions

Stop monitoring when:
- All checks pass and user confirms completion
- User explicitly stops monitoring
- Maximum iterations reached (suggest manual intervention after 30 cycles)
- Unresolvable failure detected (ask user for guidance)

## Your Task

Begin the monitoring loop now:

1. Fetch current CI status
2. If checks are pending/running, report status and wait
3. If checks failed, analyze and attempt resolution
4. If checks passed, report success
5. Ask user if they want to continue monitoring or stop

Always keep the user informed of what you're doing and what you find.
