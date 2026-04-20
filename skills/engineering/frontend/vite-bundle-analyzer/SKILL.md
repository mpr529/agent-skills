---
name: vite-dependency-analyzer
description: Analyzes TypeScript Vite production bundles with vite-bundle-analyzer JSON output and recommends dependency reductions. Use when auditing bundle size, tree shaking, duplicate dependencies, browser-native replacements, production bundle leaks, or namespace re-exports in a Vite project.
metadata:
  author: Corwin Weber
  version: "0.1"
---

# Vite Dependency Analyzer

## Goal

Produce an evidence-backed dependency audit from a production Vite build. Focus on:

- Untree-shakeable dependencies, especially non-ESM packages
- Dependencies with a large bundle footprint
- Duplicate dependencies solving the same problem
- Dependencies that can be replaced with modern browser primitives
- Test-only dependencies leaking into the production bundle
- Dependencies kept alive by namespace re-exports

## Rules

- Use the repo's existing package manager. If unclear, prefer `pnpm` for this workflow.
- **CHECKPOINT — App confirmation is mandatory.** You MUST stop and explicitly ask the user which app to analyze before installing anything, editing config, or running a build. If you detect a likely app, present your guess and wait for a yes/no. Do not proceed on silence or assumption.
- Install project dependencies first with `pnpm install` before adding the analyzer or running bundle analysis.
- Install `vite-bundle-analyzer` locally. Do not rely on a global install.
- Prefer temporary, minimal config changes. If you only changed Vite config to generate the report, revert those edits unless the user wants to keep them.
- Do not speculate. Mark uncertain items as hypotheses and show the evidence still needed.
- Read the generated JSON structure before drawing conclusions. Do not assume exact keys if the plugin output shape changes.
- Treat `@workiva/unify` as a special case. It is a strategic design-system dependency and is unlikely to be removable.
- For `@workiva/unify`, check version first. Recommend upgrading if it is below `2.26.0`, since `2.26.0+` is the target baseline for tree shakability.
- For `@workiva/unify`, prefer recommendations about version upgrades, narrower imports, and namespace/barrel cleanup instead of removal.

## Generate the report

1. **Identify the app, then STOP and ask the user to confirm before continuing.**

   Search order:
   - Check the current directory for a Vite config (`vite.config.ts`, `vite.config.mts`, `vite.config.js`, `vite.config.mjs`).
   - If none, check `app/` or `apps/` directories for a Vite config.
   - If still none, ask the user which app or directory to analyze.

   Once you have a candidate (or no candidate), **you MUST present your finding to the user and explicitly ask them to confirm or redirect you.** Use phrasing like:

   > "I found a Vite config at `apps/my-app/vite.config.ts`. Is this the app you'd like me to analyze, or should I look elsewhere?"

   **Do not proceed to step 2 until the user responds with confirmation.** No installs, no config edits, no builds.

2. Install project dependencies:

```bash
pnpm install
```

3. Install the analyzer:

```bash
pnpm add -D vite-bundle-analyzer
```

4. Add the analyzer to the confirmed app's active Vite config:

```ts
import { analyzer } from 'vite-bundle-analyzer'

export default defineConfig({
  plugins: [
    analyzer({
      analyzerMode: 'json',
      fileName: 'bundle-analysis/stats',
      openAnalyzer: false,
      summary: false,
    }),
  ],
})
```

5. Run the production build for the confirmed app:

```bash
pnpm build
```

6. Read `bundle-analysis/stats.json`. If it does not exist, inspect the Vite config and build output before continuing.

## Investigation workflow

1. Identify the largest third-party entries in `bundle-analysis/stats.json`.
2. Separate app code from dependency code. Focus on packages coming from `node_modules`.
3. For each suspicious dependency, answer:
   - How much `stat`, `gzip`, and `brotli` size does it contribute?
   - Why is it included?
   - Where is it imported or re-exported?
   - Is it ESM and therefore tree-shakeable?
   - Is usage fine-grained, or is a namespace re-export or barrel pattern forcing extra code in?
   - If the dependency is `@workiva/unify`, is the installed version at least `2.26.0`?

Use these commands repeatedly:

```bash
pnpx is-esm <package-name>
pnpm why -r -P <package-name>
```

Use source search to find import sites and re-export patterns:

```bash
rg "from ['\"]<package-name>['\"]|require\\(['\"]<package-name>['\"]\\)" src app lib packages
rg "export \\* as .* from ['\"][^'\"]+['\"]|export \\* from ['\"][^'\"]+['\"]|import \\* as .* from ['\"][^'\"]+['\"].*(\\n|.){0,400}export" src app lib packages
```

If the repo uses different source roots, adapt the search paths.

## What to look for

### Untree-shakeable dependencies

Flag a dependency when one or more of these are true:

- `pnpx is-esm <package-name>` reports that it is not ESM
- Most of the package is present in the bundle despite a narrow usage surface
- A local barrel does `export *` or `export * as ...` from the package
- The app imports a package namespace and then re-exports that namespace through a local module

Recommend:

- Replacing CJS-only packages with ESM alternatives
- Importing specific subpaths or named exports
- Removing namespace re-exports and broad barrel re-exports

Special case for `@workiva/unify`:

- Do not default to recommending removal.
- First confirm whether the installed version is below `2.26.0`.
- If it is below `2.26.0`, recommend upgrading before drawing stronger conclusions about tree shaking.
- If it is already `2.26.0+`, focus on import patterns, namespace re-exports, barrel re-exports, and actual usage shape.

### Large dependencies

Flag a dependency when it is among the largest third-party contributors or dominates a chunk.

Recommend:

- Code-splitting or lazy loading
- Smaller alternatives
- Narrower imports
- Removing the dependency if the usage is minor

### Duplicate dependencies

Look for overlapping packages in categories such as:

- Date/time libraries
- HTTP/fetch clients
- Query-string or URL helpers
- Utility libraries
- Deep merge or clone helpers
- Event emitter helpers
- Markdown, parsing, or sanitization libraries

Only report duplicates if both packages are actually imported by app code or are clearly retained through transitive usage that can be consolidated.

### Browser-native replacement candidates

Check whether current usage can be replaced by platform APIs such as:

- `URL` and `URLSearchParams`
- `fetch`
- `AbortController`
- `crypto.randomUUID()`
- `crypto.subtle`
- `EventTarget`
- `structuredClone`

Common candidates include small wrappers around URL parsing, HTTP calls, UUID generation, deep cloning, and event emitters. Only suggest removal after checking real call sites.

### Test-only dependencies in the production bundle

Look for packages such as:

- `vitest`
- `jest`
- `@testing-library/*`
- `chai`
- `sinon`
- `msw`
- mock or fixture utilities

Before flagging them, confirm:

- They appear in the production bundle JSON
- Their import path is reachable from production source
- `pnpm why -r -P <package-name>` explains the production path

### Namespace re-exports blocking tree shaking

Search for local patterns like:

- `export * from 'pkg'`
- `export * as pkg from 'pkg'`
- `import * as pkg from 'pkg'` followed by re-exporting that namespace

Do not flag plain `import * as pkg from 'pkg'` by itself. Only flag namespace patterns when the namespace is re-exported, since that is the pattern that can keep more of the dependency live than direct named imports.

## Reporting format

Use this structure:

```markdown
# Dependency Audit

## Top findings
- [severity] package-name: short problem summary, bundle impact, recommendation

## Detailed findings
### package-name
- Bundle impact: stat/gzip/brotli sizes from the JSON report
- Why included: summary from `pnpm why -r -P`
- Import sites: key source files or barrel files
- Tree-shakeability: result from `pnpx is-esm`
- Recommendation: remove, replace, split, or narrow imports
- Confidence: confirmed | likely | hypothesis

## Quick wins
- Smallest-effort, highest-impact changes

## Follow-up checks
- Items that need code changes or another build to confirm
```

## Standards

- Prefer concrete evidence over generic bundle advice.
- Tie every recommendation to bundle impact plus import provenance.
- Separate confirmed issues from likely opportunities.
- If a dependency is only transitively present, say so explicitly.
- If a package seems replaceable by browser primitives, cite the exact usage pattern that makes that true.
