# Iteration 1 benchmark (self-graded)

Runs: 3 prompts x (with skill, baseline), Sonnet subagents, no network installs. Graded by the author against `evals.json` assertions by reading outputs; not a blind grade, and no eval-viewer review was done (see PR notes).

| Eval | With skill | Baseline | Main baseline misses |
| --- | --- | --- | --- |
| 1 golden-path swap | 9/10 | 4/10 | wrote `.oxlintrc.json` not `workiva()`; turned type-aware on and added `no-console`; kept madge; no import/no-cycle |
| 2 custom rules monorepo | 6/8 | 2/8 | kept `@workiva/eslint-config`; `.oxlintrc.json`; built JS plugins unprompted; no tsconfig/type-integrity note |
| 3 ledger | 8/8 | 3/8 | used `warn` overrides (fail under denyWarnings), no per-row ledger, no test/source split |

With-skill misses fixed in the skill after this run: eval 1 did not add oxlint deps to package.json; eval 2 missed the project-references note. Eval 3 assertion 1 said 13 rows; the fixture has 12 (assertion corrected). Later iterations (2 onward) were run with a separate grader agent; their results are in `evals/results/`.
