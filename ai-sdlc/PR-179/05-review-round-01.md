# Review Round 1

**Skill:** philip-review — "Senior dev persona (15yr exp): unimpressed, looks for production bugs, edge cases, security gaps, and maintenance nightmares. Severity-rated CRITICAL/MAJOR/MINOR."
**Approved:** false
**Fix commit:** f2b19bc

### Fixed
- [MAJOR] `SKILL.md:213` (Step 4) instructs summarizing commits "since the plan commit" but never specifies how to locate that commit's SHA, or what to diff against if the branch was later rebased — the exact ambiguity that produced a real bug earlier in this project's history (an implementation log that diffed against a stale pre-rebase base and incorrectly pulled in 5 unrelated upstream commits) → added an explicit `git log -- {audit_dir}/PR-{N}/02-dev-plan.md` lookup for the plan commit SHA, with a `git merge-base`-scoped fallback if the branch has since been rebased past it.
- [MAJOR] `SKILL.md:253-258` (Step 5, code-scanning dismissal) builds `-f dismissed_comment="{why it's safe here}, ..."` by interpolating generated text directly into an inline double-quoted bash argument — backticks or `$()` in that text get interpreted as command substitution instead of literal characters, silently corrupting the dismissal comment. This exact bug class already happened in this project (a backtick-quoted word was silently dropped from a posted GitHub reply comment via the same inline-interpolation pattern) → routed the generated text through a temp file and `-F field=@file` instead of inline `-f field="..."`.
- [MINOR] `SKILL.md:297` (Step 7) says to check "any file changed in the PR" against `qa_paths` globs without specifying the diff range used to enumerate those files — same class of ambiguity as the Step 4 finding, lower stakes here (worst case is an extra or skipped QA pass rather than a wrong implementation summary) → specified the same merge-base-scoped diff Step 4 now uses, for consistency.

### Deferred
(none)

### Summary
Two real MAJOR gaps, both grounded in bugs that already happened elsewhere in this same project: an underspecified diff-scoping instruction (Step 4) that previously caused an implementation log to pull in unrelated commits, and an inline bash string-interpolation pattern (Step 5's dismissal comment) of the same shape that already silently corrupted a posted GitHub comment once before. Both fixed with concrete, previously-proven-safe alternatives. One MINOR consistency fix in Step 7 for the same diff-scoping ambiguity.
