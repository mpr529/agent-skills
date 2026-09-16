# Review Round 9

**Skill:** philip-review — "Senior dev persona (15yr exp): unimpressed, looks for production bugs, edge cases, security gaps, and maintenance nightmares. Severity-rated CRITICAL/MAJOR/MINOR." (extra round, gate re-run scoped to new commit af09a2f pushed after the prior 8-round cycle completed — drawn from `gate_pool`)
**Approved:** false
**Fix commit:** 1a62563

### Fixed
- [MAJOR] Step 0 item 6: the stateless attempt-count anchor falls back to `HEAD` when `03-implement.md` doesn't exist yet. Counting "commits since HEAD" is always zero at the moment it's computed, so `{K}` always evaluates to 1 no matter how many resolution attempts already happened — `max_merge_conflict_attempts` can never actually be enforced in exactly the case most likely to occur (a stale PR with a real conflict before any implementation has been logged), letting the skill loop indefinitely across invocations. → Replaced with deriving `{K}` from the highest existing `(attempt N)` value already present in `merge: resolve conflicts with {default_branch}` commit messages reachable from `HEAD` (max + 1, or 1 if none exist) — a fixed count that doesn't depend on a moving anchor.
- [MAJOR] Step 0 item 6 only branches on `mergeable == CONFLICTING`; GitHub computes `mergeable` asynchronously and frequently returns `UNKNOWN` for a few seconds after a push. Treating anything other than `CONFLICTING` as "not conflicting" risks silently proceeding past a conflict GitHub hasn't finished detecting yet. → Added explicit handling: `UNKNOWN` is treated as still-computing (retry after a short wait), mirroring Step 5's existing "no checks reported yet, treat as still pending" pattern for CI.
- [MAJOR] No fallback is specified if the `gh pr view {N} --json mergeable,mergeStateStatus` command itself errors — inconsistent with item 5 immediately above it, which explicitly says to note the error and proceed. Silently proceeding past an unknown merge-conflict state defeats the point of the check. → Added: retry once, then stop and report if it still fails, rather than guessing.
- [MINOR] `mergeStateStatus` is fetched but never used or explained in the gating logic. Concretely, this very PR (#179) shows `mergeStateStatus: BLOCKED` with `mergeable: MERGEABLE` (blocked on required review, not a conflict) — exactly the kind of value someone skimming the instructions could misread as part of the conflict gate. → Clarified that only `mergeable == CONFLICTING` gates this logic; `mergeStateStatus` is informational only.
- [MINOR] "Run the local test suite" names no concrete command, unlike Step 5's CI-fix flow and `/pr-prepare`'s own Step C, both of which say `make check`/`make test` explicitly. → Reworded to reference the project's own test command per repo convention, consistent with the rest of the skill.
- [MINOR] No explicit grep pattern is given for counting matching commits toward `{K}`, unlike Step 5 which spells out `grep -c 'fix: CI attempt'` verbatim. → Added an explicit pattern/command.

### Deferred
- None.

### Summary
The new Step 0 item 6 (merge-conflict detection/resolution) had the same class of gap the earlier 8 rounds caught elsewhere in this file: an attempt-counting anchor that silently fails to bound the loop it's meant to bound, plus missing handling for GitHub's async/transient `mergeable` states and command failures that the rest of the skill is otherwise careful about. All findings were MAJOR/MINOR (no CRITICAL) and have been fixed directly in the prose — no code or tests are affected since this is a markdown skill-definition file.
