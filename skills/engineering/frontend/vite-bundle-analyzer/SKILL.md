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
- Treat `@workiva/unify` as a special case. It is Workiva's required design-system dependency and should be omitted from dependency reduction analysis.
- For `@workiva/unify`, only check whether the resolved installed version is the latest available version. If it is not latest, recommend upgrading. If it is latest, say it is current and do not analyze it further.
- Do not report `@workiva/unify` as a large dependency, duplicate dependency, tree-shaking issue, browser-native replacement candidate, or namespace re-export issue because product code is expected to use it.
- Do not report a dependency problem from a single weak signal. A valid finding should explain the symptom, provenance, source pattern, and likely mechanism.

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
3. Treat every initial signal as a hypothesis, not a finding.
4. For each suspicious dependency, collect these evidence types:
   - Bundle evidence: how much `stat`, `gzip`, and `brotli` size it contributes, and which chunks contain it
   - Provenance evidence: why it is included
   - Source evidence: where it is imported or re-exported
   - Format evidence: whether it is ESM and plausibly tree-shakeable
   - Mechanism evidence: the concrete code pattern that explains the bundle outcome
   - Special-case evidence for `@workiva/unify`: resolved installed version and latest available version only
5. Before writing a finding, answer all of these:
   - What is the symptom in the bundle?
   - Why is the dependency present at all?
   - Where is the relevant import or re-export site?
   - What exact mechanism most likely caused the bundle symptom?
   - What evidence is still missing, if any?
6. Only promote a hypothesis to a finding when you have at least 2 independent evidence types, and at least 1 of them is provenance or source evidence.

Use these commands repeatedly:

```bash
pnpx is-esm <package-name>
pnpm why -r -P <package-name>
```

For `@workiva/unify`, use package metadata and the lockfile/package manager to compare the resolved installed version to the latest available version. Do not run tree-shaking, import-shape, or replacement analysis for `@workiva/unify`.

Use source search to find import sites and re-export patterns:

```bash
rg "from ['\"]<package-name>['\"]|require\\(['\"]<package-name>['\"]\\)" src app lib packages
rg "export \\* as .* from ['\"][^'\"]+['\"]|export \\* from ['\"][^'\"]+['\"]|import \\* as .* from ['\"][^'\"]+['\"].*(\\n|.){0,400}export" src app lib packages
```

If the repo uses different source roots, adapt the search paths.

## Evidence standard

Valid evidence types:

- Bundle evidence from `bundle-analysis/stats.json`
- Provenance evidence from `pnpm why -r -P <package-name>`
- Source evidence from import or re-export sites in app code
- Format evidence from `pnpx is-esm <package-name>` or package metadata
- Mechanism evidence that explains how the source pattern causes the bundle outcome

Minimum bar for a finding:

- At least 2 independent evidence types
- At least 1 provenance or source evidence type
- A short root-cause explanation connecting the source pattern to the bundle symptom

If that bar is not met, keep the item as a hypothesis and state what evidence is missing.

## Root-cause validation loop

For every candidate issue:

1. Identify the bundle symptom
2. Identify why the dependency is present
3. Identify the exact import or re-export path in source
4. Explain the mechanism connecting the source pattern to the bundle symptom
5. Check for counterevidence that weakens the claim
6. Only then recommend a fix

## Avoid weak findings

Do not conclude a root issue from:

- Package name alone
- Large size alone
- Non-ESM status alone
- `export *` alone without showing that it is relevant to the retained package
- A guessed browser-native replacement without checking actual call sites
- A duplicate-dependency claim based only on both packages existing in the lockfile

## What to look for

### Untree-shakeable dependencies

Use these as suspicion signals:

- `pnpx is-esm <package-name>` reports that it is not ESM
- Most of the package is present in the bundle despite a narrow usage surface
- A local barrel does `export *` or `export * as ...` from the package
- The app imports a package namespace and then re-exports that namespace through a local module

Only report a finding when you can show:

- Bundle evidence that the package is materially present
- Format evidence that it is non-ESM, or source evidence that import shape prevents effective tree shaking
- Provenance or source evidence showing how it enters the bundle
- A mechanism explaining why the current import or re-export pattern retains extra code

Recommend:

- Replacing CJS-only packages with ESM alternatives
- Importing specific subpaths or named exports
- Removing namespace re-exports and broad barrel re-exports

Special case for `@workiva/unify`:

- Do not include it in untree-shakeable dependency findings, even if it is large or appears broadly retained.
- Do not analyze its import patterns, namespace re-exports, barrel re-exports, replacement options, or removability.
- Only compare the resolved installed version to the latest available version.
- If it is not latest, recommend upgrading to the latest available version.
- If it is latest, report that it is current and omit it from detailed dependency findings.

### Large dependencies

Size alone is not a root cause. Only report a finding when you can show:

- Bundle evidence that the dependency is among the largest contributors or dominates a chunk
- Provenance or source evidence for why it is included
- A concrete recommendation tied to usage shape, loading strategy, or replacement options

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

Only report duplicates when you can show:

- Both packages are in the production bundle
- Both packages are actually imported by app code, or are clearly retained through transitive usage that can be consolidated
- The packages overlap in responsibility based on actual usage, not just package descriptions
- There is a plausible consolidation target

### Browser-native replacement candidates

Check whether current usage can be replaced by platform APIs such as:

- `URL` and `URLSearchParams`
- `fetch`
- `AbortController`
- `crypto.randomUUID()`
- `crypto.subtle`
- `EventTarget`
- `structuredClone`

Common candidates include small wrappers around URL parsing, HTTP calls, UUID generation, deep cloning, and event emitters.

Only suggest removal when you can show:

- Real call sites using a small subset of the dependency
- A modern browser primitive that covers that exact usage
- No obvious compatibility or ergonomics blocker for that replacement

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
- You can name the concrete path by which production code reaches the test dependency

### Namespace re-exports blocking tree shaking

Search for local patterns like:

- `export * from 'pkg'`
- `export * as pkg from 'pkg'`
- `import * as pkg from 'pkg'` followed by re-exporting that namespace

Do not flag plain `import * as pkg from 'pkg'` by itself. Only report a finding when:

- You found a local namespace re-export or broad barrel re-export
- The dependency is materially present in the bundle
- You can explain why consumers of that local module are likely retaining more of the package than direct named imports would

## Reporting format

Use this structure:

```markdown
# Dependency Audit

## Design-system version check
- `@workiva/unify`: resolved version, latest available version, and upgrade recommendation if not current

## Top findings
- [severity] package-name: short problem summary, bundle impact, recommendation

## Detailed findings
### package-name
- Claim: one-sentence description of the suspected root issue
- Evidence:
  - Bundle: stat/gzip/brotli sizes from the JSON report, plus relevant chunk names
  - Provenance: summary from `pnpm why -r -P`
  - Source: key import sites or barrel files
  - Format: result from `pnpx is-esm` if relevant
- Root cause:
  - Explain the mechanism, not just the symptom
- Counterevidence checked:
  - What would weaken this claim, and whether you found it
- Recommendation: remove, replace, split, narrow imports, or upgrade
- Confidence:
  - Confirmed: at least 3 evidence types, including source or provenance
  - Likely: at least 2 evidence types, but one important gap remains
  - Hypothesis: interesting signal, but not enough proof yet
- Verification step:
  - The smallest follow-up check or code change that would confirm the recommendation

## Quick wins
- Smallest-effort, highest-impact changes

## Follow-up checks
- Items that need code changes or another build to confirm
```

## Standards

- Prefer concrete evidence over generic bundle advice.
- Tie every recommendation to bundle impact plus import provenance.
- Omit `@workiva/unify` from dependency reduction findings except for the latest-version check.
- Separate confirmed issues from likely opportunities.
- If a dependency is only transitively present, say so explicitly.
- If a package seems replaceable by browser primitives, cite the exact usage pattern that makes that true.
- Root-cause explanations are more important than raw bundle rankings.
