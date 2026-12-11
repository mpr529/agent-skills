---
name: migrate-eslint-to-oxlint
description: >-
  Migrate a TypeScript repository from ESLint (usually @workiva/eslint-config)
  to oxlint with @workiva/oxlint-config, including type-aware lint and the
  ratchet ledger that makes it safe to turn on. Covers pre-flight detection,
  oxlint.config.ts, what ESLint keeps (custom rules, eslint-plugin-type-integrity,
  import/no-relative-packages), disable-comment and rule-name mapping, scripts,
  lint-staged, CI, knip/depcheck, editor config, rollback, and the PR sequence.
  Use when asked to replace ESLint with oxlint, adopt the frontend golden path
  linter, move off @workiva/eslint-config, turn on type-aware lint, replace
  madge with import/no-cycle, or hand off a failing golden-path `lint` check.
metadata:
  owner: FEDX
  version: "1.0"
---

# Migrate from ESLint to oxlint

oxlint (via the shared [`@workiva/oxlint-config`](https://github.com/Workiva/oxlint-config)) is the frontend golden-path linter: 50-100x faster than ESLint, type-aware, and cross-file. The radar lists oxlint as Trial but FEDX treats it as Adopt. ESLint with `@workiva/eslint-config` is **still supported**, so this is a recommended migration, not a forced one. If the user is not sure they want it, say so and stop after pre-flight.

## Rules that decide everything else

These come from the wdesk_ts (FRESH-4164, FRESH-4340) and ts-grc (EXE-769, EXE-1254) migrations. Follow them even when a shortcut looks harmless.

1. **No inline disables and no rule relaxations to get green.** Fix the finding, or put a row in the ledger (see `references/ledger.md`). A ledger row is a tracked debt; a disable comment is invisible debt.
2. **Swap commit, then fix commit.** The first commit changes tooling only; the second fixes what the new tool finds. Reviewers can then tell config from behavior.
3. **Turn type-aware on early, behind a ratchet ledger.** Do not wait until every finding is fixed. New code in clean packages is checked at once; each follow-up PR deletes its own ledger rows.
4. **Tests before source.** Test fixes have no runtime risk. Source fixes can change behavior and get their own PRs.
5. **Small PRs split by package**, with package owners as reviewers, so other teams are not blocked.
6. **Every PR calls out behavior change** in a `Behavior change` section, even if it says "none".
7. Never run `pnpm approve-build`. Tell the user to audit and approve build scripts themselves.

## 1. Pre-flight detection

Run from the repo root and each workspace root. Report the findings before changing anything.

```console
$ ls eslint.config.* .eslintrc* .eslintignore oxlint.config.* .oxlintrc.json 2>/dev/null
$ grep -rn "eslint\|oxlint\|madge\|lint-staged\|knip\|depcheck" package.json */package.json 2>/dev/null
$ grep -n "@workiva/eslint-config\|eslint-plugin\|eslint-config\|no-restricted-syntax\|rules:" eslint.config.* 2>/dev/null
$ grep -rn "eslint-disable" --include=*.ts --include=*.tsx --include=*.js --include=*.jsx . --exclude-dir=node_modules | wc -l
$ grep -rln "eslint\|madge" .github .vscode .husky scripts .cursor AGENTS.md CLAUDE.md 2>/dev/null
$ node -v; grep -n '"engines"' -A3 node_modules/@workiva/oxlint-config/package.json 2>/dev/null
```

Classify the repo:

| Signal | Meaning | Action |
| --- | --- | --- |
| `eslint.config.*` is only `workiva()` from `@workiva/eslint-config` | Golden path ESLint | Straight swap. |
| Extra `rules`, `no-restricted-syntax`, `no-restricted-imports` | Repo guardrails | Port restricted imports/types to `oxlint.config.ts` overrides; see section 4. |
| A local ESLint plugin or custom rule files | Custom rules | Stay on ESLint (section 4) unless the user wants a local oxlint JS plugin (ts-grc did, EXE-1196). |
| `@workiva/eslint-plugin-type-integrity` | Type-integrity checks | Stays; runs outside the linter. It needs TypeScript project references and tsconfig coverage to pass (ts-grc EXE-1052 found about 66 files in no tsconfig). Do not "fix" that in this migration. |
| `import-x/no-relative-packages` or `import/no-relative-packages` | Relative-imports check | oxlint does not support it (oxc#1117). Stays in ESLint. |
| `madge` in scripts/CI | File-level cycle check | Replace with `import/no-cycle` (section 3). Package-level cycles are caught by TS project references. |
| `eslint-plugin-formatjs`, `eslint-plugin-testing-library` | Shared presets | `workiva()` enables them automatically when `react-intl`/`@workiva/intl` or `@testing-library/react` is a dependency. Peers: formatjs `^6 \|\| ^7 \|\| ^8`, testing-library `^7`. Bump them first if older. |
| No `tsconfig.json` near the code | Type-aware cannot run | Skip type-aware; say so. |
| Monorepo (`pnpm-workspace.yaml`) | Many roots | Config goes at the workspace root; ledger rows are per package. |

For a workspace, also compare the root `tsconfig.json` `references` with the workspace packages. Packages missing from it (or with no tsconfig) will fail type-integrity and cannot be type-aware linted; list them in your summary and do not fix them in this migration.

Record the counts: inline disables per rule, custom rules, packages. They size the PRs.

## 2. Install and configure (PR 1, swap commit)

Let the package manager resolve versions; never copy versions from this skill. **Always write the new devDependencies into `package.json`**, even if you cannot run an install: resolve ranges with `pnpm view oxlint version` and `pnpm view @workiva/oxlint-config version` (or `npm view`), and never leave a placeholder like `latest`. Tell the user a lockfile update is still needed.

```console
$ pnpm add -D oxlint @workiva/oxlint-config
```

Create `oxlint.config.ts` at the root:

```ts
import workiva from "@workiva/oxlint-config";

export default workiva();
```

What `workiva()` gives you (verified against the package source): plugins `eslint`, `typescript`, `oxc`, `import`, `react`; `correctness` as error and `suspicious` as warn; `denyWarnings: true` (warnings fail the run); `reportUnusedDisableDirectives: "warn"`; `_`-prefixed unused variables allowed; `import/no-unassigned-import` on, allowing CSS. Add options only with a reason. The package declares `engines.node` as `^26`; check the repo's Node version and flag a mismatch.

Run it and look at the output before touching anything:

```console
$ pnpm exec oxlint
```

Then:

- Delete `.oxlintrc.json` if `@oxlint/migrate` created one: oxlint **errors** when `.oxlintrc.json` and `oxlint.config.ts` sit in the same directory (verified). `@oxlint/migrate` is only a hint generator; on flat configs it can produce an empty config. Do not trust it over `workiva()`.
- oxlint reads `.gitignore`. Without one it lints `node_modules`. Put generated files in `ignorePatterns` (for example `"**/*.gen.ts"`, since generated files carry their own `eslint-disable` header that oxlint flags as unused).
- Fix findings in the **fix commit**, not by loosening config. If a rule has more than a handful of findings, stop and use the ledger (section 5) rather than fixing hundreds of lines in the swap PR.

## 3. Rules the preset does not turn on

- **`import/no-cycle`** is not enabled by `workiva()` (verified: a two-file cycle passes clean). To replace madge add `rules: { "import/no-cycle": "error" }` in the same PR that removes madge, and delete the madge script, CI step and dependency.
- Project-specific `no-restricted-imports` guardrails are additive; keep them in `overrides`. An override **replaces** the rule config for matching files, so a second override needs its own full copy.
- Preset overrides beat top-level `rules`. To switch off a preset rule you must mirror the preset's `files` in an override. Prefer not to; see rule 1.

## 4. What ESLint keeps and what moves

Moves to oxlint: everything in `@workiva/eslint-config` (core, typescript, react, react-hooks, import, formatjs, testing-library), unused imports/variables, `no-restricted-imports`/`no-restricted-types`.

Stays on ESLint, with a stripped config containing only these:
- custom rules (`no-restricted-syntax` selectors, local plugin rules) that have no oxlint equivalent;
- `import/no-relative-packages`;
- `eslint-plugin-type-integrity`: oxlint cannot run it yet (`languageOptions.parser` for JS plugins, oxc#20373). Run `pnpm eslint-plugin-type-integrity validate` as a separate script, and in gha-ts checks through `additional-checks`.
- `eslint-config-prettier` stays while any ESLint remains (it is an optional peer of `@workiva/eslint-config`); remove it only when ESLint is gone.

If nothing stays, delete ESLint entirely: `eslint`, `@workiva/eslint-config`, `eslint.config.*`, `.eslintignore`, and ESLint-only plugins. If something stays, make `pnpm lint` run oxlint first, then the narrowed ESLint.

## 5. Type-aware lint with the ratchet ledger (PR 2)

Full procedure in `references/ledger.md`. Summary:

1. `pnpm add -D oxlint-tsgolint`; set `options: { typeAware: true }` in `workiva({...})`.
2. Run `pnpm exec oxlint` and group findings by rule x package x scope (test or source).
3. Add one `off` override row per rule/package/scope, each on its own line, so parallel PRs delete independent lines. Rules with both test and source findings get separate rows.
4. Commit this as one PR branched from master. It must pass CI with type-aware on.
5. Each follow-up ticket deletes its own rows in the same change that fixes the findings.
6. The last PR deletes the ledger; `oxlint.config.ts` is `workiva()` plus guardrails.

Auto-fixes (`oxlint --fix` type-aware) are separate PRs stacked on the ratchet PR, one per package (rule 5). `no-unnecessary-type-assertion` has false positives: removing a cast can narrow an inferred type and break `tsc`, a story or a test. Run lint, typecheck and tests; revert any single removal that breaks.

Order and risk of the usual findings:

| Rule | Where | Fix | Risk |
| --- | --- | --- | --- |
| `typescript/unbound-method` | tests first | `vi.fn<typeof fn>()` via `vi.hoisted`, arrow or `vi.spyOn`; no `(...args: unknown[]) => unknown` wrappers | tests: none; `vi.hoisted` changes mock init order |
| `typescript/no-unsafe-type-assertion` (tests) | tests | `vi.mocked(fn, { partial: true })`, `vi.fn<Signature>()`, `satisfies`, `assert(el)` | none at runtime |
| `typescript/no-floating-promises` (tests) | tests | add `await`; a test may now fail, which means it passed by accident before | suite can go red; list each |
| `typescript/no-unsafe-type-assertion` (source) | source | find the root cause (one `any` cast in a store forced casts everywhere), then guards or parsing; never `as never` or `as unknown as X` | HIGH: a guard can reject what the cast let through |
| `typescript/no-floating-promises` (source) | source | decide per site: `void` with a reason, `.catch`, or `await`; never bulk-add | HIGH: `await` changes ordering; `.catch` changes failure reporting |
| `consistent-return`, `no-misused-spread`, `await-thenable`, `no-base-to-string` | source | one PR per rule group | low to medium; call each out |
| React rules (`exhaustive-effect-dependencies`, `set-state-in-effect`, `no-unstable-nested-components`) | source | read the disable comment's reason first; prove same behavior with a test | HIGH |
| testing-library `no-node-access`, `no-container` | tests | semantic queries; if a product `aria-label` is needed, that is a production change with new translation keys | tests none; labels visible to screen readers |

Per-PR body template: **What**, **Rows removed** (ledger lines), **Behavior change** (each change, or `None`), **Verification** (lint, typecheck, tests run).

## 6. Mapping ESLint comments and rule names

- Rule-name prefixes: `@typescript-eslint/x` is `typescript/x`; `eslint-plugin-import` rules are `import/x`; `react-hooks/x` is `react/x` in the oxlint react plugin (check `pnpm exec oxlint --rules`); core rules keep their names.
- **Verified (oxlint 1.97.0):** oxlint honors `// eslint-disable-next-line @typescript-eslint/no-floating-promises`, the `typescript/...` spelling and `// oxlint-disable-next-line`, but only for rules that run. Type-aware rules (`no-floating-promises`, `no-misused-promises`, `no-unsafe-*`, `unbound-method`, `no-unnecessary-type-assertion` and the rest of tsgolint's set) run only with type-aware on. In the swap PR, type-aware is off, so their directives suppress nothing.
- An `eslint-disable` that suppresses nothing becomes a **warning** (`Unused eslint-disable directive`), and `denyWarnings` makes that fail the run. Delete dead directives in the fix commit.
- In the swap PR this includes every directive for a type-aware rule. Delete them in the fix commit and list each one (file, line, rule) in the PR. Do not turn off `reportUnusedDisableDirectives` or `denyWarnings` to keep them (rule 1). When the ratchet PR turns type-aware on, those sites become findings that its ledger rows cover, and the fix PR for that rule and package decides each one.
- Do not convert disables into new `oxlint-disable` comments en masse. For each one decide: fix it, ledger it, or (rarely) keep it as a documented exception that the user approves. Count them per rule and list them in the PR so the follow-up tickets can be sized.
- Rules that exist only in ESLint plugins are listed by `pnpm exec oxlint --rules`; anything missing there stays in ESLint (section 4).

## 7. Scripts, hooks, CI, tooling

Search the whole repo; ESLint hides outside `package.json`.

- **`package.json`**: `"lint": "oxlint"` (and `"lint:fix": "oxlint --fix"`). If ESLint stays: `"lint": "oxlint && eslint ."`. Match what CI called; do not invent new script names.
- **lint-staged / husky**: replace `eslint --fix` with `oxlint --fix`. Type-aware lint is slow on staged files, so keep hooks on the fast path and let CI run type-aware. If lint-staged was unused (ts-grc deleted it), delete it.
- **CI**: update workflow steps and any problem-matcher or sticky comment keyed to ESLint output. In gha-ts based repos, add the type-integrity `additional-checks` entry if ESLint no longer runs it. Remove the madge step if replaced.
- **knip / depcheck**: remove `eslint-*`, `@typescript-eslint/*` and `@workiva/eslint-config` from ignore lists once uninstalled; add `oxlint-tsgolint` if it is flagged unused, and check that `oxlint.config.ts` is recognized as a config entry.
- **Editor**: `.vscode/settings.json` and `extensions.json`: add the Oxc extension, drop `eslint.*` settings and `source.fixAll.eslint` if ESLint is gone. Tell the user to reload.
- **Docs and agent files**: update `AGENTS.md`, `CLAUDE.md`, `.cursor/` and CONTRIBUTING mentions of ESLint.
- Memory: ts-grc ran type-aware per package to keep memory low; if CI OOMs, split the type-aware run by package.

## 8. PR sequence

| PR | Content | Risk |
| --- | --- | --- |
| 1 | Swap: install, `oxlint.config.ts`, scripts, hooks, CI, editor, docs; swap commit then fix commit. Type-aware off. ESLint reduced or removed. | Low; fix commit may change code, call it out |
| 2 | Ratchet: `oxlint-tsgolint`, `typeAware: true`, ledger rows. No code fixes. | None at runtime |
| 3 | Type-aware auto-fixes, stacked on 2; one PR per package | Low to medium |
| 4..n | Tests by package, then source by package (small source rules first); no PR spans two packages; each deletes its own rows | tests none; source HIGH |
| last | Delete the ledger; update docs | None |

If the repo is small (few findings), PRs 2 and 3 can merge into PR 1 only when the type-aware findings are zero. Tell the user to land PR 1 quickly: it touches CI and hooks that every open PR depends on.

## 9. Rollback

Each PR above is revertible alone. To roll back PR 1: revert it (restores `eslint.config.*`, scripts, CI and lockfile). Do not leave both `oxlint.config.ts` and a half-removed ESLint config. If only type-aware causes trouble (OOM, slow CI, false positives), set `typeAware: false` in `oxlint.config.ts`; the ledger stays as the TODO list.

## 10. Common gotchas

| Gotcha | Fix |
| --- | --- |
| `import/no-cycle` assumed on | It is not in `workiva()`; add it explicitly. |
| oxlint reports lots of `node_modules` findings | No `.gitignore`; add one or `ignorePatterns`. |
| Run fails only on "Unused eslint-disable directive" | `denyWarnings` is on; delete the dead directive. In the swap PR, directives for type-aware rules are dead too (section 6). |
| Generated files flagged | Add to `ignorePatterns`, do not fix generated code. |
| A second `overrides` entry for `no-restricted-imports` drops the first | Overrides replace; copy the full rule config. |
| Turning off a preset rule at top level has no effect | Preset sets it in `overrides`; mirror its `files`. |
| "Both `.oxlintrc.json` and `oxlint.config.ts` found" | Delete `.oxlintrc.json`; only one config per directory. |
| `@oxlint/migrate` produced an empty config | Ignore it; start from `workiva()`. |
| Removing `eslint-config-prettier` while ESLint remains | Keep until ESLint is gone. |
| type-integrity silently stops running | It was part of ESLint; run `validate` separately and in CI. |
| Type-aware lint finds nothing | No `tsconfig`, or `oxlint-tsgolint` not installed. |
| `pnpm install` blocked by ignored builds | Do not approve builds yourself; ask the user. |
| Node version below `engines` | Flag it; do not silently bump Node. |

## What to hand back

Report:

- Detection results.
- The PRs prepared, and the full sequence from section 8 (swap, ratchet, auto-fixes, tests then source by package, delete the ledger), even when you make only PR 1.
- Which ESLint pieces remain and why. For custom rules, offer porting to a local oxlint JS plugin as an option, not a step.
- Each `eslint-disable` you deleted as dead, or that oxlint would report as unused under `denyWarnings`.
- The ledger size per rule, and behavior changes called out.
- Anything you could not run (for example if `pnpm install` could not reach the registry).
