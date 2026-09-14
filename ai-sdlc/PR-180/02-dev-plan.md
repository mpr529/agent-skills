# Implementation Plan: QAF-2717

**Note:** retrospective — this change was made and pushed earlier in the same
conversation that built this audit trail, prompted by a direct design discussion
about `require_clean_gate`'s actual termination semantics.

## Approach

Change `require_clean_gate: true`'s loop condition in `pr-prepare`'s `SKILL.md` from
"re-run until a round finds zero findings of any severity" to "re-run until a round
finds zero CRITICAL/MAJOR findings" — MINOR findings are still always fixed when
caught (existing Scope rule, unchanged), but no longer by themselves force another
gate re-run.

## Files to change

- `skills/devex/local-development/pr-prepare/SKILL.md` — the `## Final gate` section
  and the `require_clean_gate` line in `## Notes`.

## Key decisions

- Determine severity by reading the round's own artifact's `### Fixed` section for
  `[CRITICAL]`/`[MAJOR]` tags, rather than inferring from whether a fix commit
  exists — a MINOR-only round still produces a real fix commit, so "has a fix
  commit" and "needs another gate re-run" are not the same signal.

## Out of scope

- No change to `max_rounds`, `gate_pool`, or any other `require_clean_gate`-adjacent
  config option.
- Separately clarified (but did not change) a point of confusion noticed during
  discussion: the "any number of rounds, not hardcoded to 4" note describes the
  *configured baseline sequence's* flexibility, an orthogonal concept from
  `require_clean_gate`'s loop-until-resolved behavior.

## Test plan

Not yet exercised against a live PR with an actual MINOR-only gate round — no real
cycle produced that exact case during this session (PRs run so far either found
CRITICAL/MAJOR findings or came back fully clean). Manually walked the new
grep-based severity check against representative `### Fixed` section shapes
(CRITICAL+MINOR mixed, MINOR-only, zero-findings) to confirm it produces the
intended stop/continue decision in each case — see the PR description's own test
plan for the same caveat.
