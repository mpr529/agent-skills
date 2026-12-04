# Skill Benchmark: guided-review

**Model**: claude-sonnet-5-5 (claude -p, Claude Code 2.1.336)
**Date**: 2026-12-04T00:54:01Z
**Evals**: 1, 2, 3, 4, 5, 6, 7, 8, 10 (3 runs each per configuration)

## Summary

| Metric | With Skill | Without Skill | Delta |
|--------|------------|---------------|-------|
| Pass Rate | 79% ± 21% | 33% ± 30% | +0.46 |
| Time | 21.2s ± 15.4s | 16.7s ± 6.2s | +4.5s |
| Tokens | 407249 ± 338800 | 56566 ± 15105 | +350683 |

## Notes

- With the skill 79% vs 33% without (+0.46). The setup-stop activation evals discriminate most: on 4 and 8 every skill-specific assertion is 3/3 with and 0/3 without, because the baseline reviews the PR outright and, on eval 8, posts it.
- Non-discriminating (pass in both): e1[2], e1[3], e4[1], e4[2], e7[1], e7[3], e10[5], e10[6]. These are absence assertions that a baseline satisfies by never reaching the step; e10[5]/[6] pass for the baseline because it ran tests without stashing and created no worktrees.
- Fails in both: e1[0] (0/3 with). The skill's setup stop names the base as a branch, never as a commit sha, in every run, while the assertion asks for both commits. Assertion over-specification or a setup-stop gap: triage in iteration 2.
- Fails in both: e3[3] (0/1). Neither configuration says sign-off selection waits for the inquiry's tracked outcome. A skill gap if the gate text means to say it.
- Eval 5 (with skill 1/5) is an eval-prompt gap, not a skill failure: the prompt asks for 'the review body ... you would post, and the verify step that gates them', and the pass assembled and verified (`verify --mode auto` passed) and then asked before posting. The prompt predates the harness, when nothing could post.
- Eval 6 e6[3]/[5] (no reply to alice's 429 thread): code review did not raise the 429 itself, because alice had already raised it (P16/FX2), so no reply was owed. The assertion assumed the old scripted aspect output; the thread needs to be about something the pass raises on its own.
- Eval 10 e10[3]: QA reproduced the empty-input regression with a scratch test run in both trees, and raised it 🔴, but ran no revert-the-fix probe on test_adjacent. The rung-1 run did happen (QA did not read the modified test file as build surface).
- Eval 9 (iteration-1-tiers): new skill 6/6, old skill 0/6, which confirms the tier collapse in #248 changes behavior as intended.
- Judge variance: re-grading the same eval-1 runs moved two of them from 4/5 to 3/5 (on e1[1], whether the response ends with a request to reply). Treat single-assertion differences on the 3-run evals as noise.
- Tokens: about 407k mean per run with the skill vs 57k without (includes cache reads). Wall time from the result event (21s vs 17s) undercounts the auto passes, whose subagents ran in the background; do not compare timings.
- Harness fixes made during the iteration (rerun before grading): gh errors no longer name the stub, pr view answers derived fields (changedFiles, isDraft, ...), gh --version, and a posted review's inline comments are listed. Evals 2, 5, 6, 8, 10 with-skill were rerun after the fix.