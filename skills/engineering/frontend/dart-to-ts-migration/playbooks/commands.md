# Commands

Load before running any setup, analysis, test, generation, or TypeScript check.

Never hardcode a toolchain. Read every command from the campaign contract at
`.agents/work/campaigns/dart-to-typescript/config.json`, merged over the
built-in defaults. Use the `commands` block:

- `commands.setup` — prepare the workspace. The built-in default is a
  placeholder, so the contract sets it. Do not fetch generated interop bindings
  as a default setup step.
- `commands.analyze` — static analysis for the source package (default
  `dart run dart_dev analyze`).
- `commands.test` — the source package test command (default
  `dart run dart_dev test`).
- `commands.generate` — regenerate owned output. The built-in default is a
  placeholder, so the contract sets it. Prefer the owning target; run the broad
  generation command only when required.
- `commands.tsCheck` — the TypeScript package check. The default is a
  `pnpm -F <ts-package> run check` form; substitute the configured package
  filter. Add focused typecheck, lint, and test runs from the TypeScript
  workspace.

Some repos also declare `commands.jsbindings` for interop-binding generation.
It has no default, so an unset value means this repo has no bindings to build.
When it is set, run it only for work that consumes those bindings, from the
location the contract documents. Do not add it to routine campaign setup.

## Rules

- Resolve the exact string from the contract; if a key is absent, the
  built-in default applies. Record the exact command you ran in `RUN.md` or
  `MIGRATION.md`, not a paraphrase.
- Run analysis and tests from the owning package, not the repository root.
- For TypeScript packages, compare current siblings and check the standard
  scripts: coverage, i18n descriptions, catalog-managed versions, runtime versus
  dev dependency placement, and minimal exports.
- For application behavior, use the configured oracle (see
  [source contract and judge](source-contract-and-judge.md) and [UI](ui.md)); run
  the frozen cases recorded in `MIGRATION.md`.
- In a cloud environment, do not install or start a local functional-test
  harness that the environment does not provision; use the existing
  functional-test CI instead, and do not add candidate-specific browser hosts or
  framework packages to `defaultBranch`.
