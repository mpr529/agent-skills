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
5. **Size PRs by risk first, then by package.** The higher the risk and the less CI can prove a change is safe, the smaller the PR. Test fixes (CI covers them fully) can be larger; auto-fixes are medium; source fixes are smallest, above all behavior-changing ones (`no-floating-promises`, `no-unsafe-type-assertion` in source, React effect rules), with package-owner review. Package boundaries are the second split. This is a suggestion: the team decides the final split.
6. **Every PR calls out behavior change** in a `Behavior change` section, even if it says "none".
7. Never run `pnpm approve-builds`. Tell the user to audit and approve build scripts themselves.

## 1. Pre-flight detection

Run from the repo root and each workspace root. Report the findings before changing anything.

```console
$ ls eslint.config.* .eslintrc* .eslintignore oxlint.config.* .oxlintrc.json 2>/dev/null
$ grep -rn "eslint\|oxlint\|madge\|lint-staged\|knip\|depcheck" package.json */package.json */*/package.json 2>/dev/null
$ grep -n "@workiva/eslint-config\|eslint-plugin\|eslint-config\|no-restricted-syntax\|rules:\|typeAware\|typeIntegrity" eslint.config.* 2>/dev/null
$ grep -rn "eslint-disable" --include=*.ts --include=*.tsx --include=*.js --include=*.jsx . --exclude-dir=node_modules | wc -l
$ grep -rln "eslint\|madge" .github .vscode .husky scripts .cursor AGENTS.md CLAUDE.md 2>/dev/null
$ node -v; grep -n '"engines"' -A3 node_modules/@workiva/oxlint-config/package.json 2>/dev/null
```

Classify the repo:

| Signal | Meaning | Action |
| --- | --- | --- |
| `eslint.config.*` is only `workiva()` from `@workiva/eslint-config` | Golden path ESLint | Straight swap. Some preset rules have no `workiva()` equivalent and stop running (section 4); say which. |
| `workiva({ typeAware: true })` in the ESLint config | Type-aware ESLint today | PR 1 keeps type-aware off, so type-aware coverage drops until the ratchet PR (PR 2). Say so in PR 1 and recommend landing PR 2 right after it. |
| `workiva({ typeIntegrity: true })` in the ESLint config | type-integrity runs inside ESLint | Move it to its CLI (section 4) in PR 1, or it silently stops. |
| Extra `rules`, `no-restricted-syntax`, `no-restricted-imports` | Repo guardrails | Port restricted imports/types to `oxlint.config.ts` overrides; see section 4. |
| A local ESLint plugin or custom rule files | Custom rules | Stay on ESLint (section 4) unless the user wants a local oxlint JS plugin (ts-grc did, EXE-1196). |
| `@workiva/eslint-plugin-type-integrity` | Type-integrity checks | Stays, as a CLI: `pnpm eslint-plugin-type-integrity validate` needs no ESLint config. It needs TypeScript project references and tsconfig coverage to pass (ts-grc EXE-1052 found about 66 files in no tsconfig). Do not "fix" that in this migration. |
| `import-x/no-relative-packages` set explicitly in the repo's own config | Relative-imports check the team chose | oxlint does not support it (oxc#1117). Keep it in a narrowed ESLint only if the team asks; otherwise it is dropped like the preset's copy. |
| `madge` in scripts/CI | File-level cycle check | Replace with `import/no-cycle` (section 3). Package-level cycles are caught by TS project references. |
| `eslint-plugin-formatjs`, `eslint-plugin-testing-library` | Shared presets | `workiva()` enables them automatically when `react-intl`/`@workiva/intl` or `@testing-library/react` is a dependency. Peers: formatjs `^6 \|\| ^7 \|\| ^8`, testing-library `^7`. Bump them first if older. |
| No `tsconfig.json` near the code | Type-aware runs with default compiler options | Results may differ from `tsc`; say so and check the findings before trusting the ledger. |
| Monorepo (`pnpm-workspace.yaml`) | Many roots | Config goes at the workspace root; ledger rows are per package. |

For a workspace, also compare the root `tsconfig.json` `references` with the workspace packages. Packages missing from it (or with no tsconfig) will fail type-integrity and cannot be type-aware linted; list them in your summary and do not fix them in this migration.

Record the counts: inline disables per rule, custom rules, packages. They size the PRs.

## 2. Install and configure (PR 1, swap commit)

Let the package manager resolve versions; never copy versions from this skill and **never invent one**. Prefer `pnpm add`, which writes the resolved range and the lockfile. If you cannot reach the registry, resolve the range with `pnpm view <pkg> version` (or `npm view`) before writing it. If that also fails, do not write a guessed range (a range that does not exist, such as `^1.0.0` for a 0.x package, breaks the install): remove the ESLint packages, leave the new ones out of `package.json`, and give the user the exact `pnpm add -D ...` command to run. Either way, tell the user a lockfile update is still needed.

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

- **`import/no-cycle`** is not enabled by `workiva()` (verified: a two-file cycle passes clean). To replace madge, pass it to the preset in the same PR that removes madge, and delete the madge script, CI step and dependency:

  ```ts
  export default workiva({ rules: { "import/no-cycle": "error" } });
  ```

  Keep `workiva({...})` as the default export; do not spread its result into a hand-built object. Existing cycles then fail lint. List each one in the summary and break it in the fix commit (for example move the shared code into a third module). Never turn `import/no-cycle` off for the cyclic files: that hides the cycle madge was catching. Only if there are more than a handful of cycles, ledger them as `off` rows with a ticket (references/ledger.md), and say so.
- Project-specific `no-restricted-imports` guardrails are additive; keep them in `overrides`. An override **replaces** the rule config for matching files, so a second override needs its own full copy.
- Preset overrides beat top-level `rules`. To switch off a preset rule you need a later override whose `files` match the same files. Prefer not to; see rule 1.

## 4. What ESLint keeps and what moves

Moves to oxlint: most of `@workiva/eslint-config` (core, typescript, react, react-hooks, formatjs, testing-library), unused imports/variables, `no-restricted-imports`/`no-restricted-types`.

**Dropped by the swap** (the ESLint preset turns these on; `workiva()` from `@workiva/oxlint-config` does not, verified with `oxlint --print-config` on oxlint 1.97.0): `import-x/no-relative-packages` (no oxlint rule, oxc#1117), `import-x/no-import-module-exports` (no oxlint rule), `import-x/no-commonjs`, `import-x/no-amd`, `import-x/no-mutable-exports`, `import-x/no-anonymous-default-export` and `react-refresh/only-export-components` (oxlint has these, but the preset leaves them off). `no-self-import` and `no-absolute-path` stay on, as warnings. The golden path accepts this: the reference repos (reference_mfe_ts, reference_library_ts, reference_app_tanstack_start) have no ESLint at all. List the dropped rules in PR 1. Do not add them back to `oxlint.config.ts` by default; that is a preset decision for FEDX.

Stays on ESLint only when the team asks, with a narrowed config containing only these:
- custom rules (`no-restricted-syntax` selectors, local plugin rules) that have no oxlint equivalent;
- `import-x/no-relative-packages`, if the team wants to keep it.

Type-integrity never needs ESLint: oxlint cannot run it yet (`languageOptions.parser` for JS plugins, oxc#20373), so run `pnpm eslint-plugin-type-integrity validate` as a separate script, and in gha-ts checks through `additional-checks`, as the reference repos do. Keep `@workiva/eslint-plugin-type-integrity` installed and add it to knip `ignoreDependencies` (it is only used through its CLI).

A narrowed config no longer calls the preset, so it loses what the preset set up: the TypeScript parser (without it, ESLint cannot parse `.ts` files and rules such as a `TSEnumDeclaration` selector never fire) and the `import-x` resolver. Add them yourself, with the packages that provide them (`typescript-eslint`, and `eslint-plugin-import-x` with `eslint-import-resolver-typescript` if import rules stay); they were dependencies of `@workiva/eslint-config`:

```js
import tseslint from "typescript-eslint";
import importX from "eslint-plugin-import-x";
import noEnums from "./eslint-rules/no-enums.mjs";

export default [
  {
    files: ["**/*.{ts,tsx}"],
    languageOptions: { parser: tseslint.parser },
    plugins: { "import-x": importX, local: { rules: { "no-enums": noEnums } } },
    settings: { "import-x/resolver": { typescript: true, node: true } },
    rules: {
      "import-x/no-relative-packages": "error",
      "local/no-enums": "error",
    },
  },
];
```

`eslint-config-prettier` is loaded only by the preset's `prettier()` config. Keep it only while an ESLint config still calls the preset or extends it; a narrowed config does neither, so remove it (knip would flag it).

Packages to remove when ESLint goes (remove only those the repo lists): `eslint`, `@workiva/eslint-config`, `@eslint-react/eslint-plugin`, `eslint-plugin-react-hooks`, `eslint-plugin-react-refresh`, `eslint-config-prettier`, and any direct `typescript-eslint`, `@typescript-eslint/*`, `eslint-plugin-import-x`, `eslint-import-resolver-typescript` and `@eslint/js`; also `eslint.config.*` and `.eslintignore`. **Keep** `eslint-plugin-formatjs` and `eslint-plugin-testing-library`: `workiva()` loads them as oxlint `jsPlugins` when `react-intl`/`@workiva/intl` or `@testing-library/react` is a dependency, and oxlint exits with "requires the following packages" if one is missing (verified). Keep `@workiva/eslint-plugin-type-integrity` for its CLI. If a narrowed ESLint stays, make `pnpm lint` run oxlint first, then the narrowed ESLint.

## 5. Type-aware lint with the ratchet ledger (PR 2)

Full procedure in `references/ledger.md`. Summary:

1. `pnpm add -D oxlint-tsgolint`; set `options: { typeAware: true }` in `workiva({...})`.
2. Run `pnpm exec oxlint` and group findings by rule x package x scope (test or source).
3. Add one `off` override row per rule/package/scope, each on its own line, so parallel PRs delete independent lines. Rules with both test and source findings get separate rows.
4. Commit this as one PR branched from master. It must pass CI with type-aware on.
5. Each follow-up ticket deletes its own rows in the same change that fixes the findings.
6. The last PR deletes the ledger; `oxlint.config.ts` is `workiva()` plus guardrails.

Auto-fixes (`oxlint --fix` type-aware) are separate PRs stacked on the ratchet PR. Their risk is medium (rule 5): `tsc`, tests and lint check most of it, so they can be larger than source fixes; split by package when owners differ. wdesk_ts landed its auto-fixes as one PR across packages (FRESH-4429). `no-unnecessary-type-assertion` has false positives: removing a cast can narrow an inferred type and break `tsc`, a story or a test. Run lint, typecheck and tests; revert any single removal that breaks.

Order and risk of the usual findings:

| Rule | Where | Fix | Risk |
| --- | --- | --- | --- |
| `typescript/unbound-method` | tests first | `vi.fn<typeof fn>()` via `vi.hoisted`, arrow or `vi.spyOn`; no `(...args: unknown[]) => unknown` wrappers | tests: none; `vi.hoisted` changes mock init order |
| `typescript/no-unsafe-type-assertion` (tests) | tests | `vi.mocked(fn, { partial: true })`, `vi.fn<Signature>()`, `satisfies`, `assert(el)` | none at runtime |
| `typescript/no-floating-promises` (tests) | tests | add `await`; a test may now fail, which means it passed by accident before | suite can go red; list each |
| `typescript/no-unsafe-type-assertion` (source) | source | find the root cause (one `any` cast in a store forced casts everywhere), then guards or parsing; never `as never` or `as unknown as X` | HIGH: a guard can reject what the cast let through |
| `typescript/no-floating-promises` (source) | source | decide per site: `void` with a reason, `.catch`, or `await`; never bulk-add | HIGH: `await` changes ordering; `.catch` changes failure reporting |
| `consistent-return`, `no-misused-spread`, `await-thenable`, `no-base-to-string` | source | one PR per rule group | low to medium; call each out |
| testing-library `no-node-access`, `no-container` | tests | semantic queries; if a product `aria-label` is needed, that is a production change with new translation keys | tests none; labels visible to screen readers |

React rules (`react/exhaustive-effect-dependencies`, `set-state-in-effect`, `no-unstable-nested-components`) are **not** type-aware: they run in PR 1 (verified). Fix them in PR 1's fix commit, or, if there are more than a handful, put them in a ledger in PR 1 and burn them down with the source PRs. Risk is HIGH: read any existing disable comment's reason first and prove the same behavior with a test.

Per-PR body template: **What**, **Rows removed** (ledger lines), **Behavior change** (each change, or `None`), **Verification** (lint, typecheck, tests run).

## 6. Mapping ESLint comments and rule names

- Rule-name prefixes: `@typescript-eslint/x` is `typescript/x`; `eslint-plugin-import` and `import-x` rules are `import/x`; `react-hooks/x` is `react/x` in the oxlint react plugin; `react-refresh/only-export-components` is `react/only-export-components` (off in the preset); core rules keep their names. Check each with `pnpm exec oxlint --rules`.
- `@eslint-react/*` rules have no one-to-one names. The oxlint `react` plugin covers the same ground under its own names, for example `@eslint-react/hooks-extra/no-direct-set-state-in-use-effect` becomes `react/set-state-in-effect`. An old `@eslint-react/*` disable suppresses nothing in oxlint, so it is reported unused; map it to the rule that now fires on that line, or delete it and fix or ledger the finding. `workiva()` also fires `react/exhaustive-effect-dependencies` next to `react-hooks/exhaustive-deps` on the same line, so a site may need both handled.
- Restriction-category rules such as `typescript/no-explicit-any` are off in `workiva()`, so `@typescript-eslint/no-explicit-any` disables become unused too.
- **Verified (oxlint 1.97.0):** oxlint honors `// eslint-disable-next-line @typescript-eslint/no-floating-promises`, the `typescript/...` spelling and `// oxlint-disable-next-line`, but only for rules that run. Type-aware rules (`no-floating-promises`, `no-misused-promises`, `no-unsafe-*`, `unbound-method`, `no-unnecessary-type-assertion` and the rest of tsgolint's set) run only with type-aware on. In the swap PR, type-aware is off, so their directives suppress nothing.
- An `eslint-disable` that suppresses nothing becomes a **warning** (`Unused eslint-disable directive`), and `denyWarnings` makes that fail the run. Delete dead directives in the fix commit.
- In the swap PR this includes every directive for a type-aware rule. Delete them in the fix commit and list each one (file, line, rule) in the PR. Do not turn off `reportUnusedDisableDirectives` or `denyWarnings` to keep them (rule 1). When the ratchet PR turns type-aware on, those sites become findings that its ledger rows cover, and the fix PR for that rule and package decides each one.
- Do not convert disables into new `oxlint-disable` comments en masse. For each one decide: fix it, ledger it, or (rarely) keep it as a documented exception that the user approves. Count them per rule and list them in the PR so the follow-up tickets can be sized.
- Rules that exist only in ESLint plugins are listed by `pnpm exec oxlint --rules`; anything missing there stays in ESLint (section 4).

## 7. Scripts, hooks, CI, tooling

Search the whole repo; ESLint hides outside `package.json`.

- **`package.json`**: `"lint": "oxlint"` (and `"lint:fix": "oxlint --fix"`). If ESLint stays: `"lint": "oxlint && eslint ."`. Match what CI called; do not invent new script names.
- **lint-staged / husky**: remove `eslint` from lint-staged and do not add oxlint. The radar (husky / lint-staged) suggests running only formatting on commit; the reference repos run `{ "*": "oxfmt --no-error-on-unmatched-pattern" }`. oxlint has no flag to turn type-aware off: once `typeAware: true` is in the config, `oxlint --fix` in a hook runs type-aware fixes (including `no-unnecessary-type-assertion` removals that can break `tsc`). If the team still wants oxlint in the hook, say that cost and add `--no-error-on-unmatched-pattern`. If lint-staged was unused (ts-grc deleted it), delete it.
- **CI**: update workflow steps and any problem-matcher or sticky comment keyed to ESLint output. In gha-ts based repos, add the type-integrity `additional-checks` entry if ESLint no longer runs it. Remove the madge step if replaced.
- **knip / depcheck**: remove `eslint-*`, `@typescript-eslint/*` and `@workiva/eslint-config` from ignore lists once uninstalled; add `@workiva/eslint-plugin-type-integrity` to `ignoreDependencies` (CLI only); add `oxlint-tsgolint` if it is flagged unused, and check that `oxlint.config.ts` is recognized as a config entry.
- **Editor**: `.vscode/settings.json` and `extensions.json`: add the Oxc extension, drop `eslint.*` settings and `source.fixAll.eslint` if ESLint is gone. Tell the user to reload.
- **Docs and agent files**: update `AGENTS.md`, `CLAUDE.md`, `.cursor/` and CONTRIBUTING mentions of ESLint.
- Memory: type-aware lint is memory-heavy. ts-grc ran it per package; wdesk_ts gave the lint job a larger runner (`instance-size: medium-memory-optimized`). If CI OOMs, do one of those.

## 8. PR sequence

| PR | Content | Risk |
| --- | --- | --- |
| 1 | Swap: install, `oxlint.config.ts`, scripts, hooks, CI, editor, docs; swap commit then fix commit. Type-aware off. ESLint reduced or removed. | Low; fix commit may change code, call it out |
| 2 | Ratchet: `oxlint-tsgolint`, `typeAware: true`, ledger rows. No code fixes. | None at runtime |
| 3 | Type-aware auto-fixes, stacked on 2; medium size, split by package when owners differ | Low to medium |
| 4..n | Tests, then source (small source rules first). Size by risk, then package (rule 5): test PRs can be larger; source PRs are smallest, one behavior-changing rule at a time, with owner review. The team decides the final split. Each PR deletes its own rows | tests none; source HIGH |
| last | Delete the ledger; update docs | None |

If the repo is small (few findings), PRs 2 and 3 can merge into PR 1 only when the type-aware findings are zero. Tell the user to land PR 1 quickly: it touches CI and hooks that every open PR depends on.

## 9. Rollback

Each PR above is revertible alone. To roll back PR 1: revert it (restores `eslint.config.*`, scripts, CI and lockfile). Do not leave both `oxlint.config.ts` and a half-removed ESLint config. If only type-aware causes trouble (OOM, slow CI, false positives), set `typeAware: false` in `oxlint.config.ts`; the ledger stays as the TODO list.

## 10. Common gotchas

| Gotcha | Fix |
| --- | --- |
| `import/no-cycle` assumed on | It is not in `workiva()`; add it explicitly. |
| oxlint reports lots of `node_modules` findings | No `.gitignore`; add one or `ignorePatterns`. |
| Run fails only on "Unused eslint-disable directive" | `denyWarnings` is on; delete the dead directive. In the swap PR, directives for type-aware, `@eslint-react/*` and restriction-category rules are dead too (section 6). |
| Generated files flagged | Add to `ignorePatterns`, do not fix generated code. |
| A second `overrides` entry for `no-restricted-imports` drops the first | Overrides replace; copy the full rule config. |
| Turning off a preset rule at top level has no effect | Preset sets it in `overrides`; use a later override whose `files` match. |
| "Both `.oxlintrc.json` and `oxlint.config.ts` found" | Delete `.oxlintrc.json`; only one config per directory. |
| `@oxlint/migrate` produced an empty config | Ignore it; start from `workiva()`. |
| `eslint-config-prettier` flagged unused | Only the preset loads it; remove it once no ESLint config calls the preset. |
| oxlint exits "requires the following packages" | `eslint-plugin-formatjs` or `eslint-plugin-testing-library` was removed; `workiva()` loads them. Reinstall. |
| type-integrity silently stops running | It was part of ESLint (`typeIntegrity: true`); run `validate` separately and in CI. |
| "Failed to find type-aware linter executable" | `oxlint-tsgolint` is not installed; `pnpm add -D oxlint-tsgolint`. |
| A narrowed ESLint config reports nothing on `.ts` files | It lost the preset's TypeScript parser; add `typescript-eslint`'s parser (section 4). |
| `pnpm install` blocked by ignored builds | Do not approve builds yourself; ask the user. |
| Node version below `engines` | Flag it; do not silently bump Node. |

## What to hand back

Report:

- Detection results.
- The PRs prepared, and the full sequence from section 8 (swap, ratchet, auto-fixes, tests then source by package, delete the ledger), even when you make only PR 1.
- Which ESLint pieces remain and why, and which preset rules the swap drops (section 4). For custom rules, offer porting to a local oxlint JS plugin as an option, not a step.
- Each `eslint-disable` you deleted as dead, or that oxlint would report as unused under `denyWarnings`.
- The ledger size per rule, and behavior changes called out.
- Existing import cycles that `import/no-cycle` reports.
- Versions you could not resolve, with the `pnpm add` command to run, and anything else you could not run (for example if `pnpm install` could not reach the registry).
