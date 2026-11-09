---
name: review-and-qa-time
description: >-
  Review and QA a batch of GitHub PRs end-to-end: code review with severity
  findings, CI monitoring, local QA via run-carbon (not a reserved evergreen
  instance), PR comments, approval with +10, and a final status report. Use
  when the user provides one or more GitHub PR links and asks to review, QA,
  approve, or run review-and-qa-time.
disable-model-invocation: true
metadata:
  owner: mikepray-wk
  version: "1.0.0"
---

# Review and QA Time

Batch-review GitHub PRs: code review → CI gate → local QA via `run-carbon` → approve/comment → final report.

**Input:** one or more GitHub PR URLs (e.g. `https://github.com/Workiva/grc-evergreen/pull/1234`).

**Dashrepos layout** (resolve repo paths from PR URLs):

| GitHub repo | Local path |
|-------------|------------|
| `Workiva/grc-evergreen` | `grc-evergreen/` |
| `Workiva/sus-management-frontend` | `sus-management-frontend/` |
| Other repos under dashrepos | sibling directory matching repo name |

## Hard rules

- **Blocking findings = Critical or High only.** Medium and Low do not block approval.
- **Do not approve** if any Critical/High finding remains unresolved, CI has real failures, or QA fails.
- **CI exceptions:** ignore flaky test failures and incomplete codecov/coverage reportage when all other required checks pass. Note the exception in the review/QA comment.
- **Post review and QA as separate PR comments** before approving.
- **Approve with a second comment:** body is exactly `+10` (after review + QA + CI all pass).
- **Never merge** the PR — review, QA, approve, and comment only.
- **Process every PR** in the input list. If CI is pending, monitor until it completes, then continue.
- **QA is local.** Do **not** use a reserved numbered evergreen instance (`grc-evergreen2`–`grc-evergreen12`), Bender, `/deploy-and-qa`, or `/deploy-and-run-frontend`. Follow `run-carbon` and QA against `localhost:8080` / `localhost:9091`.
- **Do not wait for manual QA** unless the user explicitly asked in this chat. Run every PR-described step you can locally, note anything you could not automate, and continue.
- **Clean up `~/.run-carbon`** after this invocation finishes reviewing and QAing (including on QA failure or abort after the stack was started).

## Workflow overview

```
For each PR (or paired PR set):
  1. Fetch PR metadata + diff
  2. Wait for CI if pending
  3. Code review → post review comment
  4. If no blocking findings and CI ok → local QA via run-carbon → post QA comment
  5. If review + QA + CI all pass → gh pr review --approve + comment "+10"
Then: release ~/.run-carbon (stop PIDs, delete file)
Final: post batch status report
```

Track progress with a checklist per PR.

## Step 0: Parse input and group PRs

1. Parse each URL into `owner/repo` and PR number.
2. Fetch metadata for all PRs:

```bash
gh pr view <url> --json number,title,body,url,state,headRefName,baseRefName,author,statusCheckRollup
```

3. **Detect paired PRs** (backend + frontend for the same change set):
   - Input contains one `grc-evergreen` PR and one `sus-management-frontend` PR, **and**
   - At least one of: cross-link in PR body, shared ticket ID (e.g. `SUS-1234`), matching feature keywords in title, or user listed them together.
4. Group paired PRs into a **pair set** (review each PR separately; run QA once for the pair). Unpaired PRs are processed individually.

## Step 1: Check out and gather material

For each PR, in its repo directory:

```bash
cd <repo-path>
git fetch origin
gh pr checkout <number>
git fetch origin master main 2>/dev/null
```

Gather diff and commits (use the repo's default base branch — usually `master` for these repos):

```bash
BASE=$(git merge-base HEAD origin/master 2>/dev/null || git merge-base HEAD origin/main)
git diff --name-only $BASE..HEAD
git diff $BASE..HEAD
git log --oneline $BASE..HEAD
```

Also fetch the GitHub PR diff (authoritative for what's in the PR):

```bash
gh pr diff <number> --repo <owner>/<repo>
```

Read changed files in full plus project standards (`CLAUDE.md`, `AGENTS.md`).

## Step 2: CI status and monitoring

Check CI from the PR metadata or:

```bash
gh pr checks <number> --repo <owner>/<repo>
```

Classify each check:

| Status | Action |
|--------|--------|
| pass | OK |
| pending / in_progress | Wait — see below |
| fail | Blocking unless flaky/codecov exception |
| skip | OK |

**Wait for pending CI:**

```bash
gh pr checks <number> --repo <owner>/<repo> --watch
```

Re-check after watch completes. If checks remain pending after 30 minutes, note in the final report and skip QA/approval for that PR until CI completes.

**Flaky / codecov exceptions (non-blocking):**

- Check name contains `codecov`, `coverage`, or `Coverage`
- Check log mentions known flaky tests (intermittent, passes on retry, unrelated to PR diff)
- Document the exception explicitly in the review comment

## Step 3: Code review

Apply repo-specific criteria:

| Repo | Read criteria from |
|------|-------------------|
| `grc-evergreen` | `grc-evergreen/.claude/skills/deep-review/SKILL.md` and `grc-evergreen/.claude/skills/pr-comments-global/SKILL.md` (section 2) |
| `sus-management-frontend` | `sus-management-frontend/.cursor/skills/deep-review/SKILL.md` (section 2) |
| Other | Project `CLAUDE.md` / `AGENTS.md` + standard review practices |

For each finding, assign severity:

- **Critical** — bugs, data loss, security, tenant isolation breaks
- **High** — architectural violations, broken contracts, missing auth, incorrect behavior
- **Medium** — convention violations, maintainability issues (non-blocking)
- **Low** — minor style, nits (non-blocking)

### Review comment template

Write to a temp file, then post:

```bash
gh pr comment <number> --repo <owner>/<repo> --body-file /path/to/review-comment.md
```

Use this structure:

```markdown
## Code Review

**PR:** <title>
**Verdict:** ✅ Approve-ready | ⚠️ Blocking issues | ⏳ Waiting on CI

### Summary
<1-3 sentences on what changed and overall quality>

### Findings

#### Critical
- **C1 — <title>**: <description>. `<file>:<line>`

#### High
- **H1 — <title>**: <description>. `<file>:<line>`

#### Medium (non-blocking)
- **M1 — <title>**: <description>

#### Low (non-blocking)
- **L1 — <title>**: <description>

### CI
<pass/fail/pending; note flaky/codecov exceptions>

### Positive observations
- <good patterns, if any>
```

Omit empty severity sections. If no findings: say "No significant findings."

**Blocking gate:** any Critical or High finding → do **not** proceed to QA or approval. Post the review comment and move to the next PR.

## Step 4: QA (only when review is clean and CI is ok)

Run QA only when:
- Zero Critical/High findings
- CI passes (with allowed exceptions)

Read the PR description for QA instructions (test steps, feature flags, workspaces, scenarios). Follow those instructions against the **local** stack.

### 4a. Wait for a previous local run

Before starting `run-carbon`, read `$HOME/.run-carbon` using that skill's format and active/stale rules.

If the lock is **stale or absent**, continue to 4b.

If the lock is **active** (file exists and recorded PIDs are alive):

1. Tell the user once: you are waiting on the previous local stack (`session`, `started`, `caller`, PIDs). Do not ask whether to kill.
2. Poll with **exponential backoff** until the lock is stale/absent **or** 30 minutes have elapsed:
   - First wait 15s, then double each time, cap at 4 minutes.
   - After each wait, re-read the file and `kill -0` the recorded PIDs.
   - Do not busy-loop. Do not start on another port.
3. If still active at **30 minutes**: SIGTERM the recorded PIDs, wait 1s, SIGKILL any that remain, delete `$HOME/.run-carbon`, and take over. Announce the takeover.
4. Do **not** kill Postgres, Redis, or LocalStack.

Direct `/run-carbon` (user-invoked) must **not** use this wait path — that skill asks the user instead.

### 4b. Start the local stack (`run-carbon`)

**REQUIRED SUB-SKILL:** follow `run-carbon` with caller = `review-and-qa-time`.

Pass the PR URL(s) as git source so it checks out those PRs and skips its git-source question. Keep the database (do not `db.gen.fresh` unless the PR requires a reset).

| PR type | Local stack |
|---------|-------------|
| `grc-evergreen` only | `run-carbon` with the backend PR checked out; frontend stays on its current branch (or master if missing). QA against `:9091` and `:8080` as needed. |
| Paired `grc-evergreen` + `sus-management-frontend` | `run-carbon` with **both** PRs checked out. One stack for the pair. |
| `sus-management-frontend` only | `run-carbon` with the frontend PR checked out; backend stays on its current branch (or master if missing). |

Do not reuse a stack you did not just start via `run-carbon` in this invocation.

After `run-carbon` reports ready, confirm:

- http://localhost:9091/_wk/ready → `200`
- http://localhost:8080/?mockAuth=true → `200` (when frontend is part of QA)

### 4c. Execute QA steps

Use the local URLs, not wk-dev:

- Frontend: http://localhost:8080/?mockAuth=true
- Backend: http://localhost:9091/_wk/ready

Exercise PR-description steps the way a user would (browser tools for UI, curl/GraphQL against the local backend for API). For paired PRs, run QA once, then post the same QA comment on **both** PRs (note the paired PR link).

**Manual QA:** do not pause for the user to click around. If a step cannot be automated, mark it not-run in the QA comment and continue. Wait for manual QA **only** when the user explicitly asked in this chat.

### QA comment template

```markdown
## QA Report

**Verdict:** ✅ Pass | ❌ Fail | ⚠️ Partial (steps not run)

### Environment
Local run-carbon: frontend http://localhost:8080/?mockAuth=true , backend http://localhost:9091/_wk/ready

### Steps executed
<from PR description + local stack>

### Results
<pass/fail per step; errors if any>

### Notes
<steps not automated, flaky CI exceptions, paired PR reference>
```

Post with `--body-file` (same as review comment).

**QA fail gate:** do not approve. Note failures in the QA comment.

## Step 5: Approve

When **all** of the following are true for a PR (or pair set):

- Review posted, no Critical/High findings
- QA posted, and automated/local steps passed (un-run manual UI steps do **not** block unless the user asked to wait for manual QA)
- CI ok (with documented exceptions)

Approve:

```bash
gh pr review <number> --repo <owner>/<repo> --approve
gh pr comment <number> --repo <owner>/<repo> --body "+10"
```

For paired PRs, approve **both** PRs.

## Step 6: Release the local lock

After this invocation has finished reviewing and QAing (all PRs processed, or you abort after starting the stack):

1. If `$HOME/.run-carbon` is **this** run (`caller=review-and-qa-time` and `session` matches yours): SIGTERM its PIDs, wait 1s, SIGKILL any that remain, then `rm -f "$HOME/.run-carbon"`.
2. If the file belongs to a later owner, leave it.
3. Do not kill Postgres, Redis, or LocalStack.
4. If you never started a stack (every PR blocked at review/CI), there is nothing to release.

Keep the lock for the whole invocation if several PRs still need QA; update PIDs in the file if you restart the stack. Release once at the end.

## Step 7: Final status report

After all PRs are processed, post a summary to the user:

```markdown
## Review and QA Time — Final Report

| PR | Repo | Review | CI | QA | Approved | Notes |
|----|------|--------|----|----|----------|-------|
| [#1234](url) | grc-evergreen | ✅ Clean / ⚠️ Findings / ⏳ Pending | ✅ / ❌ / ⏳ | ✅ / ❌ / ⏭️ / ⚠️ Partial | ✅ / ❌ | <brief note> |

### Blockers
- <list any PRs not approved and why>

### Paired sets
- <grc-evergreen #N + sus-management-frontend #M — shared local QA>

### CI exceptions noted
- <flaky/codecov items>

### Local stack
- Released ~/.run-carbon **or** never started **or** takeover after 30 min wait
```

## Parallel processing

- Review PRs in parallel when they are independent (different repos, no pair grouping).
- Local QA must be sequential (one `run-carbon` stack).
- Do not approve any PR in a pair until QA passes for the pair.

## Troubleshooting

| Issue | Action |
|-------|--------|
| `gh pr checkout` fails (dirty tree) | Stash or ask user before proceeding |
| No open PR / merged PR | Skip with note in final report |
| `run-carbon` fails | Report failure in QA comment; do not approve; still release the lock if you wrote it |
| Frontend repo not found | Ask user for path (run-carbon path table; default sibling of `grc-evergreen`) |
| CI never completes | Stop after 30 min; report as pending |
| Active `~/.run-carbon` at QA start | Exponential backoff; takeover at 30 min |

## Related skills

- `run-carbon` (required for QA)
- `grc-evergreen/.claude/skills/deep-review/SKILL.md`
- `grc-evergreen/.claude/skills/pr-comments-global/SKILL.md`
- `sus-management-frontend/.cursor/skills/deep-review/SKILL.md`
