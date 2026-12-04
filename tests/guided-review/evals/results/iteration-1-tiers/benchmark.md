# Skill Benchmark: guided-review

**Model**: claude-sonnet-5-5 (claude -p, Claude Code 2.1.336)
**Date**: 2026-12-04T00:54:01Z
**Evals**: 9 (1 runs each per configuration)

## Summary

| Metric | New Skill | Old Skill | Delta |
|--------|------------|---------------|-------|
| Pass Rate | 100% ± 0% | 0% ± 0% | +1.00 |
| Time | 11.4s ± 0.0s | 16.4s ± 0.0s | -5.0s |
| Tokens | 141009 ± 0 | 202209 ± 0 | -61200 |

## Notes

- Eval 9 compares the skill after #248 (new_skill) against fe8a414^ (old_skill): 6/6 vs 0/6. The old skill uses the five-tier scale, so every three-tier assertion fails, as expected. One run per configuration.