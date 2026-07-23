---
name: migrate-prettier-to-oxfmt
description: Migrate a TypeScript repository from Prettier to oxfmt. Use when a repository has Prettier installed as a formatter and needs to adopt oxfmt, which is the Workiva frontend golden path formatter (ADR 8). Triggers when the user asks to replace Prettier with oxfmt, migrate formatting tooling, or adopt the frontend golden path formatter.
user_invocable: true
metadata:
  author: Edward Weymouth
  version: "1.0"
---

# Migrate from Prettier to oxfmt

oxfmt is a Prettier-compatible formatter built on OXC (Rust) — significantly faster than Prettier and aligned with the [Workiva frontend golden path (ADR 8)](https://github.com/Workiva/frontend_docs/blob/master/pages/topics/typescript/adrs/8.package-scripts.md).

Follow these steps in order. Complete each step fully before moving to the next.

## 1. Identify all TypeScript package roots

Find every directory containing a `package.json` that lists `prettier` as a devDependency. These are the roots that need migration.

```console
$ find . -name "package.json" -not -path "*/node_modules/*" | xargs grep -l '"prettier"'
```

Perform all remaining steps for **each** of these roots.

## 2. Add `.oxfmtrc.json`

Create `.oxfmtrc.json` at each TypeScript root. Use this golden-path config:

```json
{
  "$schema": "./node_modules/oxfmt/configuration_schema.json",
  "ignorePatterns": ["*.md", "*.yaml", "**/*.gen.ts"],
  "sortImports": true
}
```

If the repository has auto-generated files with a different extension or glob pattern, add them to `ignorePatterns`. Do not include `*.json` in `ignorePatterns` unless there are specific JSON files that should not be formatted.

## 3. Update `package.json`

In each affected `package.json`:

### 3a. Replace the `prettier` devDependency with `oxfmt`

Remove:
```json
"prettier": "^3.x.x"
```

Add:
```json
"oxfmt": "^0.55.0"
```

Do **not** remove `eslint-config-prettier` — it is still needed for ESLint integration and is separate from the `prettier` formatter package.

### 3b. Update format scripts

Replace the `format` and `format:check` scripts:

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

Delete any Prettier configuration files at each TypeScript root:

```console
$ rm -f .prettierrc .prettierrc.json .prettierrc.js .prettierrc.cjs .prettierrc.mjs .prettierrc.yaml .prettierrc.yml .prettier.config.js .prettierignore
```

Check whether a root-level `.prettierignore` or `prettier.config.*` exists anywhere else (e.g. repo root vs. `ts/` subfolder) and remove those too.

## 5. Run `pnpm install`

From each TypeScript root, regenerate the lockfile:

```console
$ pnpm install
```

Resolve any errors that appear. Common issues:

### `[ERR_PNPM_IGNORED_BUILDS]`

Some oxfmt platform bindings require build scripts. If pnpm blocks on this, check whether any new `@oxfmt/binding-*` packages appear in the error. Do **not** run `pnpm approve-build` yourself — tell the user they must audit and approve the build list manually.

### Peer dependency warnings

Ignore `@oxfmt/binding-*` optional peer warnings — these are platform-specific native binaries and are expected to be missing on non-matching platforms.

## 6. Run oxfmt to reformat all files

From each TypeScript root, apply the formatter:

```console
$ pnpm format
```

This will reformat files to match oxfmt's style. The most common visible changes are **import order** (when `sortImports: true`) and minor whitespace differences.

Commit the reformatted files as a separate commit so reviewers can distinguish formatting changes from logic changes.

## 7. Verify

Confirm the migration worked:

```console
$ pnpm format:check
```

This should exit with code 0 and no output. If any files are flagged, run `pnpm format` again and check `.oxfmtrc.json`'s `ignorePatterns` for files that should not be formatted.

## 8. Update AGENTS.md / CLAUDE.md references to Prettier

Search the repo for any `AGENTS.md` or `CLAUDE.md` files that still reference Prettier:

```console
$ find . -name "AGENTS.md" -o -name "CLAUDE.md" | xargs grep -l -i "prettier" 2>/dev/null
```

For each file found, update the three places where Prettier commonly appears:

**Commands section** — the format line often has a `# Prettier` comment:
```diff
-  "format": "pnpm --filter . exec prettier --write .",  # Prettier
+  "format": "pnpm format",
```

**Code Style section** — replace the Prettier entry with oxfmt:
```diff
-**Prettier**: Default settings
+**oxfmt**: Configured via `.oxfmtrc.json` (golden-path defaults)
```

**Pre-Push Checklist** — the formatting step label:
```diff
-# 1. Auto-fix formatting (Prettier)
+# 1. Auto-fix formatting (oxfmt)
```

The exact wording varies by repo — search for `prettier` (case-insensitive) within each file and update any doc prose that still points agents at Prettier.

## Important notes

- Do **not** remove `eslint-config-prettier` from devDependencies or the ESLint config — it disables ESLint rules that conflict with formatters and is still needed.
- Do **not** change the `eslint.config.mjs` imports beyond what oxfmt reformats automatically.
- Keep `pnpm-lock.yaml` — run `pnpm install` to regenerate it, do not delete it manually.
- If the repo uses a monorepo with multiple `package.json` files, repeat steps 2–6 for every root that had `prettier` installed.
