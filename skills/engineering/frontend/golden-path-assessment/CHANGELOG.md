# Changelog

All notable changes to the `golden-path-assessment` skill. Versions match `metadata.version` in `SKILL.md`.

## 1.1.0 (2026-12-14)

[Workiva/agent-skills#291](https://github.com/Workiva/agent-skills/pull/291)

### Changed

- `project-references` tells single-package repos from multi-package workspaces. In a single-package repo, such as a library, hand-written references are `aligned` without `@workiva/tsconfig-tools`. If `@workiva/tsconfig-tools` is present there, the check reports `behind` and says to remove it and the `sync-references` script. Multi-package workspaces still need `@workiva/tsconfig-tools`.
- `configDependencies` guidance: write the version only (`"@workiva/pnpm-plugin-config": "3.1.0"`), with no `+sha512-…` suffix. `pnpm-lock.yaml` holds the integrity.

### Added

- Eval fixtures `single-package-library` and `single-package-library-tsconfig-tools`, evals 7 and 8, and detector tests for both repo shapes.

## 0.1.0 (2026-12-11)

Initial release ([Workiva/agent-skills#279](https://github.com/Workiva/agent-skills/pull/279)): the detector (`scripts/assess.mjs`), checks and targets (`references/checks.json`), the assess and plan workflow, write mode (README badge and `GOLDEN_PATH.md`), and evals 1 to 6.
