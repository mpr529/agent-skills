---
name: migrate-prettier-to-oxfmt
description: Migrate a TypeScript repository from Prettier to oxfmt. Use when a repository has Prettier installed as a formatter and needs to adopt oxfmt, which is the Workiva frontend golden path formatter (ADR 8). Triggers when the user asks to replace Prettier with oxfmt, migrate formatting tooling, or adopt the frontend golden path formatter.
metadata:
  author: Edward Weymouth
  version: "3.0"
---

# Migrate from Prettier to oxfmt

oxfmt is a Prettier-compatible formatter built on OXC (Rust) — significantly faster than Prettier and aligned with the [Workiva frontend golden path (ADR 8)](https://github.com/Workiva/frontend_docs/blob/master/pages/topics/typescript/adrs/8.package-scripts.md).

## Split the migration into two pull requests

Do not do this in one PR.

| PR | What it does | Risk |
| --- | --- | --- |
| **PR 1** | Swap the formatter. `sortImports` stays off. | None at runtime. Whitespace only. |
| **PR 2** | Turn on `sortImports`. | **Functional.** Changes module execution order. |

`sortImports` reorders imports across side-effect imports, so module side effects run in a different order. A polyfill, a CSS import, or a global registration can break. That change needs its own diff and its own test run. If you bundle it with a whitespace reformat of every file in the repo, no reviewer can tell the two apart.

Ask the user which PR they want before you start. If they do not say, do PR 1.

---

# PR 1 — swap the formatter

**Goal: the smallest diff that changes the formatter.** oxfmt's defaults are not Prettier's defaults, and `.prettierignore` does not carry over on its own. If you delete the Prettier config and accept oxfmt's defaults, PR 1 restyles files that did not need to change and reformats files that were deliberately excluded. Steps 2 and 3 exist to prevent that.

## 1. Identify all TypeScript package roots

Find every directory containing a `package.json` that lists `prettier` as a devDependency. These are the roots that need migration.

```console
$ find . -name "package.json" -not -path "*/node_modules/*" | xargs grep -l '"prettier"'
```

Perform steps 2–10 for **each** of these roots.

## 2. Read the Prettier config before you delete anything

Print every Prettier config and ignore file first. You need their contents to build `.oxfmtrc.json`.

```console
$ cat .prettierrc .prettierrc.json .prettierrc.js .prettierrc.cjs .prettierrc.mjs .prettierrc.yaml .prettierrc.yml prettier.config.* 2>/dev/null
$ cat .prettierignore 2>/dev/null
```

Also check the repo root if the TypeScript root is a subfolder (for example `ts/`) — Prettier walks up, so a root-level config may be in effect.

If there is **no** Prettier config, Prettier was running on its own defaults. You still need step 3, because oxfmt's defaults differ from Prettier's.

## 3. Write `.oxfmtrc.json`

Create `.oxfmtrc.json` at each TypeScript root. Leave `sortImports` out — it belongs to PR 2.

### 3a. Copy every option from the Prettier config

oxfmt accepts the same option names as Prettier. Copy each one across verbatim. Do not drop an option because it looks like a default — pin it, so a future oxfmt default change cannot rewrap the tree.

### 3b. Pin the options whose defaults differ

These differ even when the repo had no Prettier config. Set all three explicitly:

| Option | Prettier | oxfmt | What happens if you skip it |
| --- | --- | --- | --- |
| `printWidth` | `80` | `100` | Every line between 80 and 100 columns gets rejoined. |
| `trailingComma` | `all` (Prettier 3) | `all` | Matches by default — **but** a repo that set `es5` gets a trailing comma added in every multi-line call and parameter list. |
| `sortPackageJson` | no equivalent | `true` | oxfmt reorders the keys of every `package.json` it formats. |

`sortPackageJson` is the easiest to miss. It is off in Prettier because Prettier has no such feature, so nothing in the old config mentions it. Set `"sortPackageJson": false` in PR 1. If the team wants sorted manifests, that is its own PR.

### 3c. Migrate `.prettierignore` into `ignorePatterns`

`.prettierignore` is a separate file. oxfmt has no equivalent file — the patterns belong in `ignorePatterns`. Deleting `.prettierignore` without migrating it means oxfmt formats generated code, vendored files, and anything else the repo deliberately excluded.

**oxfmt's `ignorePatterns` are case-sensitive. Prettier's `.prettierignore` matching was not.**

So a `.prettierignore` entry of `Index.html` also covered `index.html` under Prettier. Under oxfmt it covers only `Index.html`. List both spellings, or check the real filenames on disk:

```console
$ ls -1 src/legacy/
```

oxfmt reads `.gitignore` by default, so you can drop `node_modules/` and other gitignored paths. Keep an explicit entry for anything a `--no-ignore` run must still skip.

### 3d. Result

```json
{
  "$schema": "./node_modules/oxfmt/configuration_schema.json",
  "printWidth": 80,
  "singleQuote": true,
  "semi": true,
  "trailingComma": "es5",
  "sortPackageJson": false,
  "ignorePatterns": ["src/generated/", "src/legacy/Vendor.ts", "**/*.gen.ts"]
}
```

The values above come from one repo's `.prettierrc.json`. Use the values you printed in step 2, not these.

Do not add `*.json` to `ignorePatterns` unless specific JSON files must not be formatted.

## 4. Update `package.json`

### 4a. Replace the `prettier` devDependency with `oxfmt`

Let the package manager resolve the current version. Do not copy a version number out of this skill or out of another repo — oxfmt releases often, and Workiva's registry mirror can lag public npm by a release.

```console
$ pnpm remove prettier
$ pnpm add -D oxfmt
```

If you cannot run the install, read the version the repo's own registry offers and pin that:

```console
$ pnpm view oxfmt version
```

### 4b. Update format scripts

**Before:**
```json
"format": "prettier --write .",
"format:check": "prettier './**/*.{js,ts,tsx}' --check",
```

**After:**
```json
"format": "oxfmt .",
"format:check": "oxfmt --check './**/*.{js,ts,tsx}'",
```

Match the file glob in `format:check` to whatever the original `prettier` check was checking (e.g. include `json` if the original did). The `format` script does not need a glob — `oxfmt .` formats everything respecting `.oxfmtrc.json`.

## 5. Delete the Prettier config files

Only after step 3 is written.

```console
$ rm -f .prettierrc .prettierrc.json .prettierrc.js .prettierrc.cjs .prettierrc.mjs .prettierrc.yaml .prettierrc.yml prettier.config.js .prettierignore
```

Check whether a root-level `.prettierignore` or `prettier.config.*` exists anywhere else (e.g. repo root vs. `ts/` subfolder) and remove those too.

## 6. Keep `eslint-config-prettier`

Leave it installed. Do not remove it.

`eslint-config-prettier` is not the Prettier formatter — it is a config that turns off ESLint rules which fight *any* formatter, oxfmt included. [oxfmt's own migration guide](https://oxc.rs/docs/guide/usage/formatter/migrate-from-prettier.html#update-lint-rules) says to keep it if you keep using ESLint.

A grep of `eslint.config.*` is not a safe test for whether it is used. `@workiva/eslint-config` declares `eslint-config-prettier` as an **optional peer dependency** and loads it when it is installed. So a golden-path repo has no direct import and still uses it. Removing it silently re-enables `no-unexpected-multiline`, which the shared config otherwise turns off.

## 7. Run `pnpm install`

From each TypeScript root, regenerate the lockfile:

```console
$ pnpm install
```

Resolve any errors that appear. Common issues:

### `[ERR_PNPM_IGNORED_BUILDS]`

Some oxfmt platform bindings require build scripts. If pnpm blocks on this, check whether any new `@oxfmt/binding-*` packages appear in the error. Do **not** run `pnpm approve-build` yourself — tell the user they must audit and approve the build list manually.

### Peer dependency warnings

Ignore `@oxfmt/binding-*` optional peer warnings — these are platform-specific native binaries and are expected to be missing on non-matching platforms.

## 8. Run oxfmt to reformat all files

```console
$ pnpm format
```

Then read the diff before you commit it:

```console
$ git diff --stat
```

With steps 3a–3c done, the diff should be small — only the places where oxfmt and Prettier genuinely disagree. A diff that touches nearly every file means an option did not carry over. Find the option and fix `.oxfmtrc.json` rather than committing the churn.

Check specifically that no generated or vendored file appears in the diff. If one does, its ignore pattern is missing or has the wrong case.

Commit the reformatted files as a separate commit so reviewers can distinguish formatting changes from config changes.

## 9. Update references to Prettier

### 9a. `AGENTS.md` / `CLAUDE.md`

```console
$ find . -name "AGENTS.md" -o -name "CLAUDE.md" | xargs grep -l -i "prettier" 2>/dev/null
```

For each file found, update the three places where Prettier commonly appears:

**Commands section:**
```diff
-  "format": "pnpm --filter . exec prettier --write .",  # Prettier
+  "format": "pnpm format",
```

**Code Style section:**
```diff
-**Prettier**: Default settings
+**oxfmt**: Configured via `.oxfmtrc.json` (golden-path defaults)
```

**Pre-Push Checklist:**
```diff
-# 1. Auto-fix formatting (Prettier)
+# 1. Auto-fix formatting (oxfmt)
```

### 9b. CI, editor, and hook config

Prettier is often named outside `package.json`. Search the whole repo:

```console
$ grep -rn -i "prettier" .github/ .vscode/ scripts/ .husky/ 2>/dev/null
```

Update whatever you find. Two cases matter most:

- **Format-failure PR comments.** A workflow that posts a sticky comment or a CI annotation on format failure usually greps `prettier` output and keys the comment off a marker string. The marker and the parsing both need updating, or the comment stops appearing.
- **Editor format-on-save.** If `.vscode/settings.json` still names the Prettier extension as the formatter, contributors reformat with Prettier defaults on save and CI fails. Point it at the [Oxc extension](https://oxc.rs/docs/guide/usage/formatter/editors) instead, and say so in the PR description.

## 10. Verify

```console
$ pnpm format:check
```

This should exit with code 0 and no output. If any files are flagged, run `pnpm format` again and check `ignorePatterns` for files that should not be formatted.

## 11. Tell the user to land PR 1 quickly

This PR touches many files, so it conflicts with every other open PR in the repo. Say so in your summary. Suggest they warn their team and merge the same day.

---

# PR 2 — turn on import sorting

Only start this after PR 1 has merged.

## 1. Set `sortImports`

Add it to the config PR 1 produced. Keep every other option.

```json
{
  "$schema": "./node_modules/oxfmt/configuration_schema.json",
  "printWidth": 80,
  "singleQuote": true,
  "semi": true,
  "trailingComma": "es5",
  "sortPackageJson": false,
  "ignorePatterns": ["src/generated/", "src/legacy/Vendor.ts", "**/*.gen.ts"],
  "sortImports": true
}
```

## 2. Reformat

```console
$ pnpm format
```

## 3. Warn the user that this is a functional change

State plainly in your summary that this diff can change runtime behavior. Include this example of what `sortImports` does:

```ts
// before
import './zz-polyfill';
import { z } from 'zod';
import './aa-side-effect';
import React from 'react';
import { config } from './config';
import 'reflect-metadata';

// after
import './zz-polyfill';
import React from 'react';

import './aa-side-effect';
import { z } from 'zod';

import { config } from './config';
import 'reflect-metadata';
```

`react` now loads before `./aa-side-effect`, and `zod` now loads after it.

## 4. Give the user a review checklist

Do not claim this PR is safe. Hand back these checks for a human to run:

- Run the full unit and functional test suites.
- Inspect every file that imports a polyfill, a CSS or SCSS file, or a module that registers a global at import time.
- Deploy to a preview environment and load the app.

## Common mistakes

| Mistake | Consequence |
| --- | --- |
| Deleting `.prettierrc` before reading it | oxfmt's defaults reformat the repo. Quote style and line width flip everywhere. |
| Deleting `.prettierignore` without migrating it | oxfmt formats generated code and vendored files. Codegen checks that compare against a rebuild start failing. |
| Copying an ignore pattern's case from `.prettierignore` | Prettier matched case-insensitively, oxfmt does not. The file silently stops being ignored. |
| Leaving `sortPackageJson` at its default | Every `package.json` oxfmt touches gets its keys reordered. |
| Removing `eslint-config-prettier` | `@workiva/eslint-config` loads it as an optional peer. Removing it re-enables `no-unexpected-multiline`. |
| Copying an oxfmt version out of this skill | The pin goes stale, and Workiva's mirror may not have the version yet. Let pnpm resolve it. |
| Combining PR 1 and PR 2 | [files-page #115](https://github.com/Workiva/files-page/pull/115) did, and produced a 389-file diff mixing whitespace with import reordering. |

## Important notes

- Do **not** change the `eslint.config.mjs` imports beyond what oxfmt reformats automatically.
- Keep `pnpm-lock.yaml` — run `pnpm install` to regenerate it, do not delete it manually.
- If the repo uses a monorepo with multiple `package.json` files, repeat the PR 1 steps for every root that had `prettier` installed.
