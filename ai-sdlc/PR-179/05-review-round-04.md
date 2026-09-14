# Review Round 4

**Skill:** philip-review — "Senior dev persona (15yr exp): unimpressed, looks for production bugs, edge cases, security gaps, and maintenance nightmares. Severity-rated CRITICAL/MAJOR/MINOR." (gate re-run, drawn from `gate_pool` after round 3 found MAJOR findings)
**Approved:** false
**Fix commit:** 6b303c6

### Fixed
- [MAJOR] `SKILL.md:238` (round 3's own CI-attempt-counting fix) references `{IMPLEMENT_SHA}` but never derives it anywhere — the exact same undefined-placeholder bug already fixed once this session for `{default_branch}` (round 3) and the plan commit's SHA (round 1) → added the same style of derivation: `git log --oneline -- {audit_dir}/PR-{N}/03-implement.md | tail -1 | cut -d' ' -f1`.
- [MAJOR] `SKILL.md:67` (round 3's own `gh repo view` fix) produces a single space-joined string (`"owner/repo default_branch"`) but never specifies how to split it back into the `{owner}`, `{repo}`, and `{default_branch}` placeholders used throughout the rest of the doc → rewrote as a `read -r OWNER REPO DEFAULT_BRANCH <<< "$(...)"` one-liner that cleanly produces three separate shell variables.
- [MINOR] `SKILL.md:230` `gh pr checks {N} --json state,bucket 2>&1` can transiently report "no checks reported" (non-JSON) in the seconds right after a push, before GitHub has registered any check runs yet — encountered directly earlier in this same session on this same PR → noted this is a transient state to retry through, not a parse failure or hard blocker, for the fallback path where `--watch` isn't used.

### Deferred
(none)

### Summary
Two of round 3's own fixes introduced the same undefined-placeholder failure class they were supposed to eliminate (`{IMPLEMENT_SHA}`, and an unparsed combined owner/repo/branch string) — both caught and fixed here. One MINOR note added for a transient CI-checks state actually observed on this PR earlier in this session.
