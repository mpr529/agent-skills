# Skill Benchmark: golden-path-assessment 1.1.0

**Model**: Claude Code general-purpose subagent (executor); graded by the orchestrating session
**Date**: 2026-12-14
**Evals**: 7, 8 (1 run each with the new skill and with 0.1.0 from master)

## Summary

| Eval | With skill (1.1.0) | Old skill (0.1.0) |
|------|--------------------|-------------------|
| 7 single-package-library-plan | 7/7 | 5/7 |
| 8 single-package-library-remove-tsconfig-tools | 6/6 | 4/6 |
| **Total** | **13/13 (100%)** | **9/13 (69%)** |

## Old-skill misses

- Eval 7: reported project references as `behind` and planned a PR to add `@workiva/tsconfig-tools` and a `sync-references` script to a single-package library.
- Eval 8: confirmed the library as 100% aligned and did not flag `@workiva/tsconfig-tools` for removal.

## Regression check

Evals 1 to 6 were not re-run. On their fixtures, the 1.1.0 detector gives the same status for every check and the same score as 0.1.0 (compared from `--json` output). `tests/golden-path-assessment` pins all six fixture scores.
