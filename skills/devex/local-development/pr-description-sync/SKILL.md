---
name: pr-description-sync
description: Rewrite a GitHub PR's title/description so it accurately reflects the branch's current diff and reads standalone (no reference to review rounds, stacked-PR history, or superseded commits). Use whenever a PR has been rebased, had commits reordered/dropped, or just seems stale — or whenever asked to "check"/"update" a PR description.
allowed-tools: Bash(git:*), Bash(gh:*), Read, Grep, Glob
---

## Purpose

PR descriptions rot. Rebases drop files, review rounds rename functions, "depends on #NNN" stops being true the moment that PR merges, test counts drift. A description that was accurate when written becomes actively misleading — reviewers waste time looking for files that no longer change, or trust a dependency note that's already resolved. This skill re-derives the description from the current diff instead of patching the old one.

## Ground rule: diff against the present, not the history

Never trust the existing PR body, prior commit messages, or your own memory of "what this PR does" as a source of truth. The only source of truth is:

```
git fetch origin <base-branch> <head-branch>
git diff origin/<base-branch>...origin/<head-branch> --stat
```

Every file table row, every named function/tool/endpoint, every "depends on #N" claim must be checked against this diff and the current file contents — not against what a past commit message said it did. If a commit message says "adds get_foo() tool" but `grep -rn "get_foo"` finds nothing, the feature was renamed or reverted since — describe what's actually there now.

## Procedure

1. **Identify the PR.** From an explicit PR number/URL, or `gh pr view --json number` on the current branch if none given.

2. **Fetch current state.**
   - `gh pr view <n> --json title,body,baseRefName,headRefName,mergeable`
   - `git fetch origin <base> <head>`
   - `git diff origin/<base>...origin/<head> --stat` for the full file list, then per-file `git diff` for anything the old description makes a specific claim about.

3. **Audit every claim in the existing description** against that diff:
   - **File table rows** — does the file still appear in the diff? Does the stated change (function/class/endpoint name) still exist in the file (`grep`)? A file already merged into the base branch (e.g. via a dependency PR that landed) should be dropped from the table entirely — it's no longer this PR's contribution.
   - **"Depends on #N" / "stacked on #N" notes** — check `gh pr view N --json state`. If merged, delete the note; don't just reword it to past tense. The reader doesn't need the history, only the current state.
   - **Named functions/tools/endpoints** — grep for the literal name. Renames happen silently across review rounds (e.g. `get_foo` → `list_foo`); use whatever name is live now.
   - **Test counts / "make test passes"** — re-run the suite (or use the latest CI run's summary) rather than carrying forward a stale number. If some failures are pre-existing/unrelated flakiness, verify that by running the failing tests in isolation before asserting it's not this PR's fault, and say so explicitly rather than omitting the failures.
   - **Migration numbers, config keys, env vars** — confirm they exist at the stated path in the current tree.

4. **Rewrite standalone.** The reader is a reviewer who has never seen this PR before and does not care how it got here. Cut:
   - References to review rounds, round numbers, or "address findings from round N"
   - "Carried from #N" / "stacked PR" framing — if code from another PR is now just part of the base branch, it's not this PR's concern at all
   - Any narrative about what changed between versions of the PR
   
   Keep:
   - What the PR does, now, in the present tense
   - A file-by-file table of the actual current diff
   - Concrete operational detail a reviewer needs (rate limits, auth model, migration behavior, test plan)

5. **Append the audit trail link when artifacts exist, as the last section.** Check whether the PR has any artifacts in the ai-sdlc-artifacts service (`artifacts_base_url` and `artifacts_api_key_source` come from `~/.claude/skills/pr-lifecycle/pr-lifecycle.yml`):

   ```
   curl -s "$BASE_URL/artifacts/<repo>/<pr-number>" -H "Authorization: Bearer $API_KEY" | jq '.artifacts | length'
   ```

   If the count is above 0, the body ends with exactly this block (header, blank line, URL on its own line). `<repo>` is the repo name without the org (`gh repo view --json name -q .name`):

   ```
   ## Agentic Audit Trail

   https://h.wk-dev.wdesk.org/s/ai-sdlc-artifacts/<repo>/<pr-number>
   ```

   If the count is 0 (or the call fails), omit the section and remove any existing one: a link to an empty page reads as a bug. Never duplicate the section; replace an existing one. Nothing goes after it.

6. **Apply and report.** `gh pr edit <n> --body-file <tmp-file>` (write the body to a scratch file first — don't pass multi-line bodies inline). Then tell the user what specifically changed (stale claims removed, renames fixed, sections dropped) — not just "updated the description."

## When NOT to touch something

- Don't invent sections the original didn't have unless the diff clearly needs them to be understood (e.g. a new rate limit needs a rate-limit table even if the old PR never had one).
- Don't touch the title unless it's actually wrong — titles rot far less than bodies.
- If the diff is empty or trivial (e.g. a one-line fix), a short description is correct — don't pad it to match a template.
