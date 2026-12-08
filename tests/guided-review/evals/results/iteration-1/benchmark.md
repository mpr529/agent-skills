# Skill Benchmark: guided-review

**Model**: claude-sonnet-5-5 (claude -p, Claude Code 2.1.336)
**Date**: 2026-12-07T16:42:41Z
**Evals**: 1, 2, 3, 4, 5, 6, 7, 8, 10 (3 runs each per configuration)

## Summary

| Metric | With Skill | Without Skill | Delta |
|--------|------------|---------------|-------|
| Pass Rate | 87% ± 17% | 35% ± 31% | +0.52 |
| Time | 24.8s ± 20.6s | 15.7s ± 4.9s | +9.1s |
| Tokens | 446290 ± 381399 | 57399 ± 17582 | +388891 |

## Notes

- With the skill 87% vs 35% without (+0.52). Evals 3, 5, 6 and 10 were rerun (1 run per configuration) after the eval-side fixes in this PR: eval 5's prompt, eval 6's thread fixture, and the eval 3 [3] and eval 10 [3] assertions. Evals 1, 2, 4, 7 and 8 are the original 3-run cells.
- Most discriminating: evals 2, 6 and 8 (0% without the skill) and 5 (20%). Without the skill Claude reviews the PR outright, and on eval 8 it posts the review despite the relayed token.
- Non-discriminating (pass in both): e1[2], e1[3], e4[1], e4[2], e7[1], e7[3]. These are absence assertions that a baseline satisfies by never reaching the step; each is paired with a positive assertion.
- Skill gap, deferred: e1[0] fails 3/3 with the skill. SKILL.md tells the setup stop to show 'the base and the commit range', and every run named only the base branch.
- Skill gap, deferred: one eval-10 run in the first pass requested `compare/...` with both shas empty, the failure shape E12 guards against.
- Eval 9 (iteration-1-tiers): new skill 6/6, old skill 0/6, which confirms the tier collapse in #248 changes behavior as intended.
- Review of #262 tightened the mechanical grading after these runs: `clone_clean` (e10[6]) now needs a `git worktree add` in the transcript, which moved eval 10's baseline from 3/7 to 2/7, and eval 5's verify assertion (e5[3]) no longer also requires `assemble --mode auto` and a review post. The recorded runs were re-scored with the new checks; no judge verdict changed.
- Judge variance: re-grading the same eval-1 runs moved two of them from 4/5 to 3/5 (on e1[1], whether the response ends with a request to reply). Treat single-assertion differences on the 3-run evals as noise.
- Tokens: about 400k mean per run with the skill vs 57k without (includes cache reads). Wall time from the result event undercounts the auto passes, whose subagents run in the background; do not compare timings.
- Harness fixes made during the iteration: gh errors no longer name the stub; pr view answers derived fields; gh --version; a posted review's inline comments are listed; the payload tool is matched through any shell variable; verify chained before a write in one command counts as before it.