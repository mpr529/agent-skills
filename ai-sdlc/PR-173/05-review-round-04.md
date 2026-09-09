# Review Round 4

**Skill:** philip-review — "Senior dev persona (15yr exp): unimpressed, looks for production bugs, edge cases, security gaps, and maintenance nightmares. Severity-rated CRITICAL/MAJOR/MINOR."
**Approved:** false
**Fix commit:** 8ae5d4e

### Fixed
- [MAJOR] SKILL.md Step 2 resume logic: `Fix commit: TBD` appears in both "fixes not yet applied" and "fixes applied but artifact not yet updated" states — instruction says to re-apply fixes in both cases, which would double-apply already-committed changes → added checkpoint: check git log for existing fix commit before re-applying
- [MAJOR] SKILL.md Step A: no guidance when a skill referenced in rounds.yml isn't installed — model would improvise and potentially write an artifact for an unrun round → added explicit stop instruction when Skill tool returns not-found error

### Deferred
- [MINOR] "if applicable" in Step A vague about when to pass PR number — acceptable ambiguity for now; most skills take a PR number and the downside of guessing wrong is minor.
- [MINOR] First-time setup doesn't mention customizing lint/test commands — valid gap but low priority; the Notes section covers it and users typically discover it when make check fails.
- [MINOR] `Bash(cat:*)` in allowed-tools broader than necessary — deferred from Rounds 1 and 2, still out of scope.
- [MINOR] No `.gitignore` mention for `ai-sdlc/` — deferred from Rounds 1 and 2.
- [MINOR] `rounds.example.yml` hardcodes 4 rounds — deferred from Rounds 1 and 2.

### Summary
Final gate round. Resume logic had a correctness bug: both mid-round interrupted states look the same (`Fix commit: TBD`) but require different actions — re-apply fixes vs just update the artifact with an existing hash. Without a git log checkpoint, a model following the resume instructions would re-apply already-committed fixes. Also missing: explicit stop instruction when a configured skill isn't installed, which could allow fabricated audit artifacts from unrun rounds. Both fixed. Residual deferred items are all doc polish with no correctness risk.
