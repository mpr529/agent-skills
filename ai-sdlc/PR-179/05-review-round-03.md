# Review Round 3

**Skill:** code-review — "Multi-dimension review across correctness, efficiency, simplification, and test coverage. Findings adversarially verified before reporting." (gate re-run, drawn from `gate_pool` after round 2 found MAJOR findings)
**Approved:** false
**Fix commit:** b1642eb

### Fixed
- [MAJOR] `SKILL.md:203` Step 4's precondition ("new commits exist since the plan commit") is satisfied by pr-lifecycle's own README-update chore commit from Step 3, not just real implementation work — on a fresh invocation right after planning, Step 4 would see that commit, diff it (excluding `{audit_dir}/**`), get an empty result, and falsely record implementation as done → precondition now explicitly requires a commit that touches files outside `{audit_dir}/`, not just any commit.
- [MAJOR] `SKILL.md:58` direct self-contradiction: this line says Slack notifications post "to the same thread `/pr-prepare` uses," while Step 6 correctly says the opposite ("do not open a second Slack thread... not injected into pr-prepare's thread") → corrected line 58 to match Step 6's actual (correct) behavior.
- [MAJOR] `SKILL.md:289` (from round 2's own fix) instructing the agent to "fold pr-prepare's rows into the 2-column schema when transcribing" has no enforcement point — `/pr-prepare`'s own Step D unconditionally appends its native 3-column row and pushes on its own, unaware of pr-lifecycle's table at all, so the round-2 fix was vacuous → root-caused properly this time: changed pr-lifecycle's own bootstrap README table (Step 1) from 2-column `| Step | Status |` to 3-column `| Step | Skill | Status |`, so `/pr-prepare`'s native 3-column appends are structurally compatible with no transcription step required at all. Updated every step's README-row instruction (1–5, 7, Finalization) to the 3-column shape.
- [MAJOR] `SKILL.md:236` `max_ci_fix_attempts` has no persisted counter — a session ending after one fix attempt loses all memory of it, so a later invocation restarts counting from zero and the documented cap becomes unenforceable across invocations → attempts are now counted from git history instead of memory: each fix commit is tagged `fix: CI attempt {K} for PR #{N} — ...`, and before each new attempt the count of matching commits since `03-implement.md`'s commit is the authoritative attempt number, not an in-memory counter.
- [MINOR] `SKILL.md:114` references "Step 0.5," which doesn't exist as a numbered item (Step 0 uses plain items 1–7) — the same class of stale cross-reference already fixed at three other locations in round 2, missed here → reworded to reference the actual item.

### Deferred
(none — carried-forward deferrals from round 2 remain accurately scoped)

### Summary
Found that round 2's own README-schema fix was unenforceable (prose telling the agent to reformat rows that `/pr-prepare` writes and pushes autonomously, with nothing intercepting that write) and fixed it at the root by making pr-lifecycle's own table schema natively compatible instead. Also found two more real correctness gaps: a false "implementation done" positive triggered by the skill's own bookkeeping commit, and a CI-fix-attempt cap with no state to enforce it across separate invocations. Both fixed with concrete, git-history-derived mechanisms rather than assumed in-memory state.
