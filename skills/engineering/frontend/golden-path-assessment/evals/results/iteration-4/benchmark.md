# Skill Benchmark: golden-path-assessment

**Model**: Claude Code CLI default model (executor and grader)
**Date**: 2026-12-11T23:35:37Z
**Evals**: 1, 2, 3, 4, 5, 6 (runs per eval: 2 with skill, 1 without)

## Summary

| Metric | With Skill | Without Skill | Delta |
|--------|------------|---------------|-------|
| Pass Rate | 99% ± 4% | 48% ± 39% | +0.51 |
| Time | 14.2s ± 9.1s | 16.5s ± 5.9s | -2.3s |
| Tokens | 156670 ± 61596 | 138226 ± 33002 | +18444 |
## Follow-up

One with-skill miss (eval 3, run 2): the report's scorecard listed scored and advisory rows together, so its `Scored: 20/20` could not be checked against the 23 rows. SKILL.md now requires a scored/advisory column. Eval 3 re-run twice with the skill after that change: 8/8 both times (not included in the numbers above).
