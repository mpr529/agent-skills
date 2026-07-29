---
name: align-golden-path
description: >
  Sync this repo's AGENTS.md with Workiva's frontend golden path. Fetches the latest ADRs,
  developer stories, tech radar, and Thursday CoP Client Tech meeting notes from Google Drive,
  then updates repo-local AI coding guidance to stay aligned. Run after each Thursday CoP meeting
  or any time golden path guidance may have changed.
user_invocable: true
metadata:
  owner: FEDX
  version: "1.0.0"
---

# Align Golden Path

Keep this repo's AI coding guidance (`AGENTS.md`, `.agents/`) in sync with Workiva's frontend
golden path. Run this skill after each Thursday CoP Client Tech meeting, or any time you want to
check alignment.

## Overview

1. Read current `AGENTS.md` and the last sync record
2. Fetch all golden path sources in parallel
3. Identify new, changed, and deprecated recommendations
4. Update `AGENTS.md` in place — preserve structure, integrate changes naturally
5. Write a sync record to `.agents/golden-path-sync.md`
6. Report what changed and what needs manual review

---

## Repo Classification

Before fetching sources, identify the repo type — this determines which reference repos apply and
what tooling gaps to check:

| Indicator | Repo type |
|-----------|-----------|
| `manifest.yaml` at root, `@workiva/microfrontend` in deps | MFE |
| Published packages with `publint`, `tsdown` build | Library |
| Both MFE app package + published library sub-packages | Mixed monorepo |

**Tooling split by type:**

| Concern | MFE (`reference_mfe_ts`) | Library (`reference_library_ts`) |
|---------|--------------------------|----------------------------------|
| Build tool | Vite | tsdown |
| Knip config | `knip.jsonc` | `knip.json` |
| Extra packages | `@workiva/microfrontend`, `@workiva/vite-plugin-microfrontend`, TanStack Router, `manifest.yaml` | `publint` |
| CI shape | CDN deploy + FEWs comments | Build + publish |

**Shared by both:** `oxfmt`, `@workiva/eslint-config`, `knip`, `husky`, `lint-staged`, `@workiva/tsconfig`.

For a **mixed monorepo** (MFE app + library packages), apply MFE tooling to the app package and
library tooling to each library sub-package. Check both reference repos.

---

## Sources

### Source 1 — frontend_docs ADRs

**Tool:** `mcp__github__get_file_contents` (owner: `Workiva`, repo: `frontend_docs`)

List all ADR files:
```
pages/topics/typescript/adrs/
```
(Use `mcp__github__get_repository_tree` with `path_filter: "pages/topics/typescript/adrs"` to enumerate them.)

For each `.md` file (skip `index.md` and `assets/`):
- Read its content via `mcp__github__get_file_contents`
- Extract frontmatter: `title`, `date`, `status` (`accepted` | `proposed`)
- Extract the **Decision** and **Consequences** sections
- Note whether this is newer than the last sync date

**ADR → AGENTS.md mapping** — these ADRs directly govern guidance in AGENTS.md:

| ADR file | Governs in AGENTS.md |
|----------|----------------------|
| `2.package-management.md` | Always use `pnpm`; pin exact version in `packageManager` field |
| `4.lints.md` | ESLint flat config, lint rules |
| `6.vite-and-vitest.md` | Build tool (Vite), test runner (Vitest) |
| `7.type-check-settings.md` | TypeScript strict mode, tsconfig preset |
| `8.package-scripts.md` | Standard script names (`format`, `lint:fix`, `typecheck`, `test:unit`) |
| `10.dependency-linting-knip.md` | Knip for unused dependency detection |
| `12.nodejs-version-requirements.md` | Minimum Node.js version |
| `13.nodejs-version-management.md` | `.tool-versions`, `packageManager`, `engines` field |
| `16.tsconfig-architecture.md` | tsconfig sub-config structure (app/node/test) |
| `20.path-aliases.md` | Path alias conventions |
| `21.shared-pnpm-configuration.md` | `pnpm-workspace.yaml` config patterns |
| `22.commit-all-lockfiles.md` | Lockfile commit policy |

For ADRs with status `proposed`: note in the sync record but do not update AGENTS.md — proposed ADRs are not yet the standard.

For ADRs with status `accepted`: if the decision conflicts with or is absent from AGENTS.md, queue an update.

---

### Source 2 — Developer Stories (timely updates)

**Tool:** `mcp__github__get_file_contents` (owner: `Workiva`, repo: `frontend_docs`)

```
pages/developers-story/index.md
```

The file embeds a `developersStoryEntries` array with `date`, `title`, and `href` for each story.
Parse the JavaScript object literal to extract entries. For each entry newer than the last sync date:

1. Derive the file path: convert `href` (e.g. `/developers-story/2026-05-08-pin-node-24-pnpm-10`)
   to `pages/developers-story/2026-05-08-pin-node-24-pnpm-10.md`
2. Fetch and read that file
3. Extract the concrete recommendation ("what to do" / "what to avoid")
4. Determine which section of `AGENTS.md` it affects

**Developer stories take precedence over ADRs** when they conflict — they represent more recent
operational guidance.

---

### Source 3 — Tech Radar

**Tool:** `WebFetch` → `https://radar.frontend.workiva.dev`

Extract entries in each quadrant:
- **Adopt** — actively use in new work
- **Trial** — safe to explore; not yet standard
- **Assess** — watch but don't commit
- **Hold** — stop using in new code; avoid

From the fetched HTML/content, look for technology names in each quadrant. If the page renders as a
SPA and content is sparse, also try `WebFetch` on individual entries like
`https://radar.frontend.workiva.dev/patterns/package-json-devEngines/` for specific items
referenced in developer stories.

Flag any technology currently recommended in AGENTS.md that appears on **Hold**. Propose removing
or annotating it.

---

### Source 4 — Reference Repos

**Tool:** `mcp__github__get_file_contents`

The golden path splits into two reference repos. Read the applicable one(s) based on the
[Repo Classification](#repo-classification) above:

- **MFE template** (owner: `Workiva`, repo: `reference_mfe_ts`) — applies to any package that
  deploys as a micro-frontend
- **Library template** (owner: `Workiva`, repo: `reference_library_ts`) — applies to any package
  published to an npm registry

For each applicable reference repo, read:
- `AGENTS.md` — patterns, caveats, and non-obvious constraints that may apply here
- `README.md` — architectural intent, setup steps

Note any patterns that:
- Are absent from this repo's AGENTS.md but broadly applicable
- Conflict with this repo's AGENTS.md (flag as "needs manual review")

Also read `pages/golden-path/reference-repos.md` from `frontend_docs` to get the current full list
of reference repos. If new reference repos have been added, note them in the sync record.

---

### Source 5 — CoP Client Tech Meeting Notes (Google Drive)

**Tool:** `mcp__claude_ai_Google_Drive__search_files`

Search for recent meeting notes:
```
query: "CoP Client Tech"
```

Look for documents modified after the last sync date. For each document found:
1. Read it with `mcp__claude_ai_Google_Drive__read_file_content`
2. Extract:
   - Decisions made (adopt X, deprecate Y, standardize on Z)
   - Open items / things to watch for next meeting
   - Links to new ADRs, proposals, or Slack threads
   - Any explicit "action items" for frontend teams

If Google Drive authentication is not available or no documents are found, note this in the sync
record and continue — CoP notes are optional.

If the most recent document is from a Thursday more than 7 days before today, note that as "CoP
notes may be stale — check if meeting notes were uploaded."

---

## Step-by-step execution

### Step 1 — Read current state

1. `Read` `AGENTS.md` in the current repo root
2. `Read` `.agents/golden-path-sync.md` if it exists; extract `last_synced` date
3. If no sync record exists, treat `last_synced` as `2024-01-01` (ingest everything)

### Step 2 — Fetch all sources in parallel

Make all GitHub MCP calls and the WebFetch call concurrently. Do not wait for one before starting
the others.

### Step 3 — Identify changes

Produce an internal change list with entries of the form:

```
[NEW|CHANGED|DEPRECATED|CONFIRMED] <source> → <what changed> → <AGENTS.md section affected>
```

Examples:
```
[CHANGED] ADR 2 → pnpm exact version updated to 10.33.2 → Commands section
[NEW] Developer Story 2026-05-08 → pin Node ^24.0.0 in engines field → Commands section
[DEPRECATED] tech-radar/Hold → <technology X> → remove from Code Style section
[CONFIRMED] ADR 4 → ESLint flat config → already correct, no change needed
```

### Step 4 — Update AGENTS.md

Apply all `[NEW]`, `[CHANGED]`, and `[DEPRECATED]` items.

**Rules:**
- Integrate changes naturally into existing sections — do not add "Golden Path" headers
- Update version numbers in place (e.g. pnpm version in Commands, Node version in Pre-Push)
- For deprecated items: remove if a clear replacement exists; annotate with
  `⚠️ Deprecated — prefer X` if migration is non-trivial
- Do not reorder or restructure existing sections
- Do not touch repo-specific sections (Dart integration, FEWS, wdesk_ts-specific patterns)
- Do not modify `docs/decisions/` — those are this repo's own ADRs, not the golden path ADRs
- If a golden path recommendation conflicts with a repo-specific override, do NOT apply the
  golden path change — add it to "Needs manual review" in the sync record instead

### Step 5 — Write sync record

Create or overwrite `.agents/golden-path-sync.md`:

```markdown
---
last_synced: <YYYY-MM-DD>
sources:
  frontend_docs_adrs: <SHA of last ADR file fetched>
  developer_stories_latest: <date of most recent story ingested>
  tech_radar: <YYYY-MM-DD retrieved>
  reference_mfe_ts: <SHA of AGENTS.md fetched>
  cop_notes_latest: <date of most recent doc, or "not available">
---

# Golden Path Sync Record

## Last sync: <date>

### Changes applied to AGENTS.md
- <bullet per change>

### Already aligned — no change needed
- <bullet per confirmed item>

### Needs manual review
- <item> — <why it needs a human decision>

### CoP notes ingested
- <date> — <document title> — <key decisions extracted>

### Skipped / unavailable
- <anything not fetched and why>
```

### Step 6 — Report

Print a concise summary:
- ADRs checked: N total, M new or changed since last sync
- Developer stories: N ingested
- Tech radar: retrieved / unavailable
- CoP notes: N documents, most recent from <date> / unavailable
- AGENTS.md: N changes applied, M items need manual review
- Next recommended sync: next Thursday (date)

---

## Tooling Alignment Playbook

When running this skill on a repo that needs actual tooling changes (not just AGENTS.md updates),
use this playbook. These are code and config changes in the target repo itself.

### Pre-flight: baseline checks

Before creating any migration PRs, verify these baseline items. They are zero-risk and should go
in the first PR regardless of anything else.

**Renovate**
Many older Workiva repos have no Renovate setup at all (no `renovate.json`, no
`.github/workflows/renovate.yaml`). Check for both files. If either is missing, create them:

`renovate.json`:
```json
{
  "$schema": "https://docs.renovatebot.com/renovate-schema.json",
  "extends": ["github>Workiva/gha-renovate"]
}
```

`.github/workflows/renovate.yaml`:
```yaml
name: Renovate
on:
  workflow_dispatch:
  schedule:
    - cron: "0 0 * * 6"
permissions:
  contents: read
  id-token: write
  pull-requests: write
jobs:
  run:
    uses: Workiva/gha-renovate/.github/workflows/renovate.yaml@v1.0.11
```

**pnpm-workspace.yaml security settings**
The golden path requires both settings in the root `pnpm-workspace.yaml`:
```yaml
settings:
  trustPolicy: no-downgrade
  blockExoticSubdeps: true
```
Add them if absent.

**@workiva/pnpm-plugin-config version**
Check `pnpm-workspace.yaml` `configDependencies` for `@workiva/pnpm-plugin-config`. The current
version is `2.0.30` (as of 2026-07-29). The `configDependencies` format uses a
`version+sha512-hash` security pin — see [Common gotchas](#common-gotchas) below for details.

### Migration sequence

**The number and scope of PRs is not fixed — it requires human judgment per repo.** How far the
repo has drifted from the golden path and what makes sense to batch together will vary. Some repos
may need only one or two PRs; others may need more. Do not prescribe a specific count without
first assessing the repo's current state.

The guiding principles are: lowest-risk changes first, formatter changes after linting (to keep
diffs readable), and structural changes last.

**Example sequence (5 PRs, used for the CMC MFE alignment):**

1. **CI tooling first** — `gha-ts` version bumps, add Renovate if missing, bump
   `@workiva/pnpm-plugin-config`. Zero risk; establishes a clean baseline.
2. **ESLint** — Replace custom config with `@workiva/eslint-config`. Contained change; may surface
   new lint errors — fix them in the same PR.
3. **Formatter** — `prettier` → `oxfmt`. Large file-count diff but purely cosmetic. Do this
   *after* ESLint so formatting churn doesn't obscure lint changes.
4. **Dead code + hooks** — `depcheck` → `knip`; add `husky` + `lint-staged` pre-commit hooks.
5. **TypeScript project references** — `@workiva/tsconfig` / `@workiva/tsconfig-tools`. Most
   structural change; assess compatibility with existing tsconfig before attempting.

For a **mixed monorepo**, assess each package independently — the MFE app and library
sub-packages may need to move through this sequence at different paces.

### Common gotchas

**ESLint: `@workiva/eslint-config` default export is async**

`@workiva/eslint-config` exports an async function — it returns a `Promise<config[]>`. The
simple case works fine because ESLint itself accepts a `Promise<config[]>` as the default export:

```js
export default workiva({ typeIntegrity: true })
```

However, if you need to extend the config with additional overrides, you must `await` the call
inside an async IIFE or top-level await:

```js
// Correct — spread the resolved array
export default [...(await workiva({ typeIntegrity: false })), extraConfig]

// Wrong — throws "not iterable" (Promise is not spreadable)
export default [...workiva({ typeIntegrity: false }), extraConfig]

// Wrong — causes "Unexpected key '0' found" (array of [Promise, config])
export default [workiva({ typeIntegrity: false }), extraConfig]
```

**ESLint: root `package.json` must have `"type": "module"`**

`eslint.config.js` must load as an ES module. Without `"type": "module"` in the root
`package.json`, Node.js treats the file as CommonJS, which can cause ESM-related warnings and
broken module interop. `reference_mfe_ts` already sets `"type": "module"` — add it if absent.

**ESLint: remove `eslint.config.ts` from tsconfig includes — and watch for `"files": []`**

When a repo uses `eslint.config.ts`, it is often listed in the `include` array of
`tsconfig.base.json` so TypeScript can type-check it. After migrating to `eslint.config.js`:
- Remove `eslint.config.ts` from the tsconfig `include` array
- Remove the `jiti` devDependency — it was only needed to load `.ts` ESLint config files

If `eslint.config.ts` was the *only* entry in the `include` array, removing it causes TypeScript
to fall back to its default behaviour: include all files in the project root, including the new
`eslint.config.js`. This triggers a TS2883 error. Fix: add `"files": []` to `tsconfig.base.json`.
A base config should not target any files directly — `"files": []` makes that explicit.

**ESLint: `typeIntegrity: true` requires working project references**

`typeIntegrity: true` depends on tsconfig project references being correctly configured for
`@workiva/eslint-plugin-type-integrity`. In a repo where project references are not yet set up
or do not match the plugin's expectations, set `typeIntegrity: false` in the ESLint migration PR.
Enable it in the tsconfig-tools PR once project references are correct.

**ESLint: `pnpm approve-builds` cleanup after adding new deps**

Some new ESLint dependencies (e.g. `eslint-import-resolver-typescript` pulling in `unrs-resolver`)
require a native build step. Running `pnpm approve-builds` interactively adds `allowBuilds` entries
to `pnpm-workspace.yaml`. After running it, remove any entries that are already managed by
`@workiva/pnpm-plugin-config` — the plugin logs warnings identifying the duplicates.

**pnpm-workspace configDependencies sha format**

`configDependencies` entries in `pnpm-workspace.yaml` use a `version+sha512-hash` format for
security pinning. Example:
```
@workiva/pnpm-plugin-config: "2.0.30+sha512-wRi91+AkXXRB6YF1qaT7lN5lJMKWMipQ4YvqJNZ+/XBi1JF1HUvn68j020bjbcCBI+XDqJ/Weygr9g3BoxRs6g=="
```
Do not fabricate the hash. Find the correct sha512 from the corresponding lockfile entry for that
package version, or copy the full pin string from the reference repo's `pnpm-workspace.yaml`.

---

## What NOT to change

- Repo-specific patterns (Dart interop, FEWS deployment, wdesk_ts package structure)
- Sections the golden path doesn't govern (e.g. compound component patterns, Unify-specific rules)
- Any line that has a repo-specific override comment
- The structure or ordering of `AGENTS.md` sections
- Anything in `docs/decisions/` — that's this repo's own decision log

---

## First run (no prior sync record)

On first run with no `.agents/golden-path-sync.md`:
1. Ingest all ADRs regardless of date
2. Ingest all developer stories
3. Produce a full diff of what the golden path says vs what AGENTS.md currently says
4. Apply non-conflicting changes
5. List conflicts in "Needs manual review"
6. Prompt the user: "CoP notes were not found / not available. Make sure meeting notes from
   Thursday's CoP Client Tech session are uploaded to Google Drive for future syncs."

---

## Commit

After updating files, stage and commit with:

```
chore: align golden path [YYYY-MM-DD]
```

Do not push — let the user review the diff and push when ready.
