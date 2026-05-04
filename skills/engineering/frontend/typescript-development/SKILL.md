---
name: typescript-development
description: Use this skill when modifying, testing, formatting, or validating TypeScript projects that use pnpm-based local development workflows.
metadata:
  owner: FEDX
  version: "1.0.0"
---

# TypeScript Local Development

## Core rules

- Use `pnpm` as the package manager.
- Do not use `npm`, `npx`, `yarn`, or `bun` unless the repository explicitly documents an exception.
- Prefer existing package scripts over inventing commands.
- Read `package.json` before running scripts.
- Respect any repo-local instructions such as `AGENTS.md`, `README.md`, or package-level documentation.
- If repo-local instructions conflict with this skill, follow the repo-local instructions and mention the conflict.

## Dependency setup

When dependencies need to be installed, use:

```bash
pnpm install
```

Do not delete lockfiles or regenerate dependency state unless explicitly required.

## Unit tests

Run unit tests with:

```bash
pnpm test
```

When making a focused change, prefer targeted tests first if the repository exposes a targeted test runner pattern, then run the broader test command before finishing.

Do not claim tests passed unless they were actually run and passed.

## Type checking

Validate TypeScript types with:

```bash
pnpm typecheck
```

Type errors must be resolved, not suppressed, unless the user explicitly approves a suppression and it is narrowly scoped.

## Formatting

Format code with:

```bash
pnpm format
```

Run formatting after code changes unless the task is read-only.

## Dependency checks

Check dependency health with:

```bash
pnpm depcheck
```

Use this when adding, removing, or significantly changing imports, dependencies, or package usage.

If `depcheck` reports unused or missing dependencies:

1. Verify whether the finding is real.
2. Fix real issues.
3. Avoid removing dependencies that are used dynamically, by framework convention, or in generated code unless you confirm they are safe to remove.
4. Report any false positives.

## Recommended validation flow

Before finishing a TypeScript code-change task, run the relevant subset of:

```bash
pnpm test
pnpm typecheck
pnpm format
pnpm depcheck
```

For small changes, run the checks relevant to the change. For larger changes, run all four unless the repository documents a different workflow.

## Fix loop

When any command fails:

1. Capture the important error output.
2. Identify the likely root cause.
3. Make the smallest safe fix.
4. Re-run the failed command.
5. Continue until passing or blocked.

Do not mask failures by weakening tests, skipping checks, or removing assertions unless the user explicitly asks and the change is justified.

## Final response requirements

When finishing, report:

- Files changed.
- Commands run.
- Whether each command passed or failed.
- Any issues that remain.
- Any commands that should have been run but could not be run, with the reason.

Use concise, factual wording.
