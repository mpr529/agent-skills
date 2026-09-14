# Review Round 5

**Skill:** philip-review — "Senior dev persona (15yr exp): unimpressed, looks for production bugs, edge cases, security gaps, and maintenance nightmares. Severity-rated CRITICAL/MAJOR/MINOR." (gate re-run, drawn from `gate_pool` after round 4 found MAJOR findings)
**Approved:** false
**Fix commit:** 98b4819

### Fixed
- [MAJOR] `pr-lifecycle.example.yml:21` says "Leave empty to always require QA review of every PR," but `SKILL.md`'s Step 7 logic ("check whether any file changed in the PR matches a glob in `qa_paths`... if not, N/A") never special-cases an empty/unset list — "any file matches one of zero globs" is vacuously false, so an empty `qa_paths` actually always auto-marks N/A, the exact opposite of the documented behavior → added the empty-list special case to Step 7: no `qa_paths` configured means no path narrowing, so every PR requires QA.

### Deferred
(none)

### Summary
Verified round 4's fixes directly: the `read -r OWNER REPO DEFAULT_BRANCH <<<` derivation and the `{IMPLEMENT_SHA}`/attempt-counting `git log` commands both run correctly against this repo's real state. Found one new, independent bug while reviewing the example config against the skill's actual runtime logic — a real behavioral contradiction between what the config file promises and what the skill does. Fixed.
