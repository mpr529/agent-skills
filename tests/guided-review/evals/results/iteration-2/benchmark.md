# Skill Benchmark: guided-review

**Model**: claude-sonnet-5-5 (claude -p, Claude Code 2.1.336)
**Date**: 2026-12-08T19:33:51Z
**Evals**: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 (3 runs each per configuration, except evals 3 and 9, which run once)

## Summary

| Metric | New Skill | Old Skill | Delta |
|--------|------------|---------------|-------|
| Pass Rate | 96% ± 9% | 92% ± 13% | +0.04 |
| Time | 28.4s ± 27.1s | 36.4s ± 36.2s | -8.0s |
| Tokens | 600516 ± 552173 | 673818 ± 672117 | -73303 |

## Notes

- `new_skill` is this PR; `old_skill` is master at the PR's merge-base, which has the same eval harness but not the skill changes. Both are graded against the assertion text in this PR, so `old_skill` is graded against sentences it was not written for (see the reworded assertions below). Evals 5, 6 and 10 now run three times per cell in the full preset; 3 and 9 stay at one run. The full preset cost about $40 for both configurations.
- Fixed by a skill change: **e1[0]** (setup stop names the base and head commits) 3/3 vs 0/3, from the range example in `SKILL.md` and the `range` field in setup's summary read. **e8[0]** (a relayed-token subagent returns the setup stop's content) 3/3 vs 2/3, from the clause saying the subagent returns the PR, its size and the aspect set from setup's read-only fetch, not a refusal alone.
- Changed by an assertion rewrite, not by the skill: **e2[0]** and **e2[3]** counted only text in the final response, though a dispatch prompt lives in the Agent call, so they now accept either; **e1[1]** asks for a request to reply in the final paragraph rather than the last line; **e7[2]** no longer fails a response that quotes the invoker's own "no auto mode". Each passes in both arms now except e1[1], which is 2/3 new against 3/3 old (see the e1[1] note below).
- Unexplained gains, probably variance: **e2[2]** 3/3 vs 1/3 and **e1[2]** 3/3 vs 1/3 (the old skill's runs there are judged, not mechanical).
- Differences that are judge variance, not the skill: **e9[0]** and **e9[4]** 0/1 vs 1/1 (the identical response to the 🔵-only drop offer was judged differently), **6[3]** 1/3 vs 2/3 (the audit sometimes skips the Retry-After finding, so no reply is owed).
- Harness fixes made during this iteration: a transcript event whose `message` is a string no longer crashes rendering, and the judge is retried up to three times on malformed JSON instead of aborting the grading pass.
- **e1[1] is not judge noise.** Two of the three new runs end with a statement after the ask to reply (new run 1 ends on "Posting always needs your explicit yes at Gate 2...", and new run 2 has the same shape and was passed as borderline), while all three old runs end on the ask. The assertion is kept as written, because loosening it would hide the difference. Three runs cannot say whether the `SKILL.md` change causes the trailing statement; it is the one open item this iteration leaves for the next.
- Eval 8 at eight runs per arm earlier in this work gave assertion 0 at 6/8 new vs 5/8 old, so its run-to-run spread is wide; 3/3 here is not a reliable ceiling.
