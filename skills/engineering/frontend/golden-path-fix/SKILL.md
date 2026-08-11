---
name: golden-path-fix
description: >
  Orchestrate the full golden path remediation pipeline: resolve owner, open fix PRs from
  adherence findings, assign reviewers, and surface escalation instructions. Run this after
  /adherence has produced a findings doc. Use when someone asks to fix golden path gaps,
  apply adherence findings, or remediate a repo against the golden path.
user_invocable: true
allowed-tools: Bash, Read, Write, AskUserQuestion, mcp__github
metadata:
  owner: edward.weymouth@workiva.com
  version: "0.1.0"
---

# Golden Path Fix

Orchestrate the full remediation pipeline. This is the only skill that chains audit →
ownership → fix PRs → reviewer assignment. All component skills (find-owner, mend-owner,
escalate) are stateless; this skill is the only one that knows about pipeline sequencing.

**Arguments:** `$ARGUMENTS` (optional: path to target repo — defaults to current directory)

---

## Step 1 — Locate target and findings

```bash
TARGET="${ARGUMENTS:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
REPO_NAME=$(basename "$TARGET")
FINDINGS="$TARGET/.agents/golden-path-findings.md"
```

If `$FINDINGS` does not exist:
```
No findings doc found at .agents/golden-path-findings.md.
Run /adherence first, then re-run /golden-path-fix.
```
Exit.

---

## Step 2 — Resolve owner

Invoke `/find-owner $TARGET`.

Read `$TARGET/.agents/owner.json`. Check `confidence`:

- `high` or `medium` → proceed to Step 3
- `low` → proceed to Step 3 with a warning: "Owner confidence is low — reviewer assignment may
  be incorrect. Consider running /mend-owner to establish ownership first."
- `none` → invoke `/mend-owner $TARGET`, then exit:
  ```
  No owner found. A draft CODEOWNERS PR has been opened: <mend_pr url>
  Review and merge it to establish ownership, then re-run /golden-path-fix.
  ```

---

## Step 3 — Open fix PRs from findings

Read the **Recommended Remediation Sequence** section of `.agents/golden-path-findings.md`.

For each PR in the sequence:
1. Create a branch: `fix/golden-path-<repo-name>-pr<N>`
2. Apply the changes listed for that PR (use sub-agents if needed for complex changes)
3. Open the PR with a description referencing the findings doc
4. Record the PR URL

If no remediation sequence exists in the findings doc, read the Critical and Major findings
sections and construct a sensible sequence (Quick fixes first, then Medium, then Involved).

---

## Step 4 — Assign reviewers

For each PR opened in Step 3:

Use `mcp__github__update_pull_request` or the GitHub review request API to request a review
from `owner.github` in `owner.json`.

If `owner.github` is empty: skip assignment and note in the summary.

---

## Step 5 — Surface summary and exit

Print:

```
Golden Path Fix: <repo-name>
Opened <N> PRs:

  PR 1 — <title> (<effort>): <url>
  PR 2 — <title> (<effort>): <url>
  ...

Reviewer assigned: @<handle> (<confidence> confidence)
Escalation chain: owner → tpm → pm → dm

If no review activity in 48 hours, run:
  /escalate .agents/owner.json <pr-url-1> <pr-url-2> ...
```

---

## Phase 2 note (not implemented)

A future cloud agent monitoring layer will watch the golden path site, radar, ADRs, and docs
reference sites for drift. On change, it will run `/adherence` across affected repos, create a
plan, and invoke `/golden-path-fix` non-interactively. All skills in this pipeline are already
designed for non-interactive invocation to support this path.
