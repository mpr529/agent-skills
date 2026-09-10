---
name: migrate-prettier-to-oxfmt
description: Migrate a TypeScript repository from Prettier to oxfmt. Use when a repository has Prettier installed as a formatter and needs to adopt oxfmt, which is the Workiva frontend golden path formatter (ADR 8). Triggers when the user asks to replace Prettier with oxfmt, migrate formatting tooling, or adopt the frontend golden path formatter.
metadata:
  author: Edward Weymouth
  version: "2.0"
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

## 1. Identify all TypeScript package roots

Find every directory containing a `package.json` that lists `prettier` as a devDependency. These are the roots that need migration.

```console
$ find . -name "package.json" -not -path "*/node_modules/*" | xargs grep -l '"prettier"'
```

Perform steps 2–8 for **each** of these roots.

## 2. Add `.oxfmtrc.json`

Create `.oxfmtrc.json` at each TypeScript root. Leave `sortImports` out — it belongs to PR 2.

```json
{
  "$schema": "./node_modules/oxfmt/configuration_schema.json",
  "ignorePatterns": ["*.md", "*.yaml", "**/*.gen.ts"]
}
```

If the repository has auto-generated files with a different extension or glob pattern, add them to `ignorePatterns`. Do not include `*.json` in `ignorePatterns` unless there are specific JSON files that should not be formatted.

## 3. Update `package.json`

### 3a. Replace the `prettier` devDependency with `oxfmt`

Remove `"prettier": "^3.x.x"` and add `"oxfmt": "^0.66.0"`.

Check the [oxfmt npm page](https://www.npmjs.com/package/oxfmt) for the current version before you pin one.

### 3b. Update format scripts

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

## 4. Remove Prettier config files

```console
$ rm -f .prettierrc .prettierrc.json .prettierrc.js .prettierrc.cjs .prettierrc.mjs .prettierrc.yaml .prettierrc.yml .prettier.config.js .prettierignore
```

Check whether a root-level `.prettierignore` or `prettier.config.*` exists anywhere else (e.g. repo root vs. `ts/` subfolder) and remove those too.

## 5. Remove `eslint-config-prettier` if nothing imports it

`eslint-config-prettier` is not the Prettier formatter. It is a config that turns off ESLint rules which fight a formatter. Modern ESLint configs usually do not enable those rules at all, so in most repos the package is dead weight left behind by the migration.

**Check before you touch it:**

```console
$ grep -rn "eslint-config-prettier" eslint.config.* .eslintrc* 2>/dev/null
```

- **No match** — nothing imports it. Remove `eslint-config-prettier` from `devDependencies`.
- **A match** — the ESLint config imports it. Leave both the import and the dependency alone.

Do not skip this check in either direction. Removing the dependency while the ESLint config still imports it breaks lint. Leaving it when nothing imports it is why 33 Workiva repos now carry an unused `eslint-config-prettier`.

## 6. Run `pnpm install`

From each TypeScript root, regenerate the lockfile:

```console
$ pnpm install
```

Resolve any errors that appear. Common issues:

### `[ERR_PNPM_IGNORED_BUILDS]`

Some oxfmt platform bindings require build scripts. If pnpm blocks on this, check whether any new `@oxfmt/binding-*` packages appear in the error. Do **not** run `pnpm approve-build` yourself — tell the user they must audit and approve the build list manually.

### Peer dependency warnings

Ignore `@oxfmt/binding-*` optional peer warnings — these are platform-specific native binaries and are expected to be missing on non-matching platforms.

## 7. Run oxfmt to reformat all files

```console
$ pnpm format
```

With `sortImports` off, this produces whitespace-only changes. Commit the reformatted files as a separate commit so reviewers can distinguish formatting changes from config changes.

## 8. Update AGENTS.md / CLAUDE.md references to Prettier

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

The exact wording varies by repo — search for `prettier` (case-insensitive) within each file and update any doc prose that still points agents at Prettier.

## 9. Verify

```console
$ pnpm format:check
```

This should exit with code 0 and no output. If any files are flagged, run `pnpm format` again and check `.oxfmtrc.json`'s `ignorePatterns` for files that should not be formatted.

## 10. Tell the user to land PR 1 quickly

This PR touches many files, so it conflicts with every other open PR in the repo. Say so in your summary. Suggest they warn their team and merge the same day.

---

# PR 2 — turn on import sorting

Only start this after PR 1 has merged.

## 1. Set `sortImports`

```json
{
  "$schema": "./node_modules/oxfmt/configuration_schema.json",
  "ignorePatterns": ["*.md", "*.yaml", "**/*.gen.ts"],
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
import "./zz-polyfill";
import React from "react";

import "./aa-side-effect";
import { z } from "zod";

import { config } from "./config";
import "reflect-metadata";
```

`react` now loads before `./aa-side-effect`, and `zod` now loads after it.

## 4. Give the user a review checklist

Do not claim this PR is safe. Hand back these checks for a human to run:

- Run the full unit and functional test suites.
- Inspect every file that imports a polyfill, a CSS or SCSS file, or a module that registers a global at import time.
- Deploy to a preview environment and load the app.

## Important notes

- Never combine PR 1 and PR 2. [files-page #115](https://github.com/Workiva/files-page/pull/115) did, and produced a 389-file diff mixing whitespace with import reordering.
- Do **not** change the `eslint.config.mjs` imports beyond what oxfmt reformats automatically.
- Keep `pnpm-lock.yaml` — run `pnpm install` to regenerate it, do not delete it manually.
- If the repo uses a monorepo with multiple `package.json` files, repeat the PR 1 steps for every root that had `prettier` installed.
