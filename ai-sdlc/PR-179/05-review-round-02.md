# Review Round 2

**Skill:** code-review — "Multi-dimension review across correctness, efficiency, simplification, and test coverage. Findings adversarially verified before reporting."
**Approved:** false
**Fix commit:** 0fb80f4

### Fixed
- [MAJOR] `SKILL.md:207,301` `{default_branch}` is used in two merge-base fallback commands but never derived anywhere in the skill → Step 0 now derives owner, repo, and default branch in one `gh repo view` call (also fixes the owner/repo parsing finding below).
- [MAJOR] `SKILL.md:68` Step 0 fetches PR `state` but never branches on it — only "no PR at all" stops the skill, so a MERGED/CLOSED PR is treated as workable → added an explicit stop condition for `state in (MERGED, CLOSED)`.
- [MAJOR] `SKILL.md:295-299` Step 7 only runs when pr-prepare's cycle result is exactly `Ready for external review`; pr-prepare's other terminal state, `Residual findings — see round {N}`, is never mentioned, so a `max_rounds`-exhausted pr-prepare cycle stalls the whole audit trail forever with no stop-and-report → added an explicit stop condition after Step 6 for the Residual-findings case, and a cross-reference from Step 7's guard.
- [MAJOR] `SKILL.md:101` (README table schema) pr-lifecycle bootstraps a 2-column `| Step | Status |` table but `/pr-prepare`'s own Step D appends 3-column `| N | Skill | Verdict |` rows — colliding schemas in the same file → Step 6 now spells out the exact 2-column adaptation to use when transcribing pr-prepare's round rows (`| 05 (round {N}) — {SKILL_NAME} | {verdict} |`), matching what this session's own dogfooding on PR #180 and this PR already did by hand.
- [MAJOR] `SKILL.md:122` hardcodes literal `$JIRA_TOKEN` instead of the configurable `jira_token_env` value the config section (line 57) says is loaded for exactly this purpose → reworded to match the existing Slack pattern ("substitute `$JIRA_TOKEN` with the actual env var name from `jira_token_env`").
- [MINOR] `SKILL.md:33,54,58` three internal cross-references point at the wrong step (the `02-plan-review-N.md` artifact note and the plan-review rationale both say "see Step 2" — actually Step 3; Slack-thread ownership says "(see Step 5)" — actually Step 6), confirmed against `pr-lifecycle.example.yml`'s own correct labeling → fixed all three references.
- [MINOR] `SKILL.md:67` owner/repo derivation via manual `git remote get-url origin` parsing breaks on the SSH remote form (`git@github.com:owner/repo.git`) → folded into the `gh repo view` fix above, which resolves owner/repo directly regardless of remote URL scheme.
- [MINOR] `SKILL.md:309` claims QA should follow "this repo's own CLAUDE.md convention," which is false in agent-skills itself (no CLAUDE.md exists here) and misleading for any other repo this portable skill is installed into → reworded to check the target repo's own conventions if any, rather than asserting a specific one.
- [MINOR] `SKILL.md:230` Step 5 has the agent hand-roll a poll loop around `gh pr checks {N} --json state,bucket` when `gh pr checks {N} --watch` already blocks and polls to a terminal state natively → reworded to use `--watch` as the polling primitive.

### Deferred
- [MINOR] `pr-prepare/SKILL.md`'s own Step 1 owner/repo derivation has the identical `git remote get-url origin` parsing weakness this PR just fixed in pr-lifecycle — tracked as shared follow-up debt; fixing it means touching the already-merged, separately-owned `pr-prepare` skill, out of scope for this PR.
- [MINOR] The GitHub code-scanning false-positive precedent/dismissal workflow lives only in pr-lifecycle's Step 5, not in `pr-prepare` — a team adopting only `pr-prepare` gets no equivalent support. This is architecturally consistent as-is: `pr-prepare` has no CI-step concept at all (diff-review only), so CI remediation logic belongs where CI is actually handled. Moving it to a shared location both skills draw from is a larger cross-skill redesign beyond this ticket.

### Summary
Nine real findings, five of them MAJOR: two genuine stall/failure modes (an undefined `{default_branch}` placeholder, and no handling for pr-prepare's "Residual findings" terminal state), a real functional bug (ignoring the configurable `jira_token_env`), a missing guard against operating on a merged/closed PR, and a cross-skill README schema collision with `/pr-prepare` that this session's own manual dogfooding had already silently worked around by hand. All fixed. Two lower-priority items deferred as shared debt with the already-merged `pr-prepare` skill, out of scope for a PR that only touches `pr-lifecycle`.
