---
name: golden-path-assessment
description: >-
  Assess a Workiva frontend repo against the golden path (the Adopt ring of
  radar.frontend.workiva.dev plus FEDX ecosystem version targets) and produce a
  scored report and an ordered PR plan to close the gaps. Use when asked how far a
  repo is from the golden path, what to migrate next, or to plan a golden path
  alignment, or to add a golden path badge or findings file to the repo.
  Orchestrates the migrate-* skills; does not change code itself and does not
  edit AGENTS.md.
metadata:
  owner: FEDX
  version: "1.1.0"
---

# Golden Path Assessment

Assess, then plan. Never edit the target repo's source in this skill. The only files it writes in the repo are the report below and, in write mode, `README.md` and `GOLDEN_PATH.md`.

## Workflow

1. **Assess.** Run the detector from the target repo root:

   ```bash
   node <skill-dir>/scripts/assess.mjs . --json > /tmp/golden-path.json
   ```

   It classifies every package (`root`, `mfe`, `library` = published (not `private`, with `publishConfig` or `files`), `internal` = private or unpublished workspace package, `app`) and returns one result per check with `status` (`aligned`, `behind`, `missing`, `avoid`) and `evidence`. Trust these results; do not re-derive them by hand.
2. **Verify freshness.** Read `references/checks.json` `radar.last_reviewed` and `targets.as_of`. If older than 30 days, refresh before reporting:
   - Rings: `Workiva/frontend-radar`, `source/radar/*.md` (`ring:` in the frontmatter).
   - Versions: the FEDX Ecosystem Adoption Sourcegraph insights dashboard.
   Update `checks.json`; say what moved.
3. **Interpret.** For each non-aligned result, check it against repo context the detector cannot see (an intentional override in AGENTS.md or an ADR, a Dart-hosted package, a pending PR). Move such items to "Needs a human decision" instead of the plan.
4. **Plan.** Group the remaining gaps by `pr_group` and order by group number (lowest risk first; formatter after linter so diffs stay readable; tsconfig last). Within a group, order by dependency. For example, a repo not yet on pnpm adopts pnpm (`1-ci-baseline`) first; then in `2-toolchain` the pnpm version bump and `@workiva/pnpm-plugin-config` go together, because adopting the plugin is step 1 of `migrate-pnpm10-to-pnpm11`. For each group give: the gaps, the hand-off skill from `pr_groups[group].skills` (name a missing skill as a gap instead of improvising), risk, and effort. Do not fix a fixed PR count; merge small groups, split large ones, per repo.
5. **Report.** Write `golden-path-assessment.md` in the repo root (uncommitted) with the sections below. In write mode, follow the write mode section instead.

## Report format

- **Score**: the detector's percent and its `Scored:` / `Advisory:` counts, copied as printed, plus the targets date. Adopt and Avoid checks are scored; Trial and convention checks are advisory and never lower the score. Do not recount rows yourself.
- **Scorecard**: table of check, package, scored or advisory (`ring` adopt or avoid is scored; anything else is advisory), status, evidence. The scored rows must add up to the `Scored:` total.
- **Plan**: ordered PRs as described in step 4.
- **Needs a human decision**: repo-specific overrides, ambiguous evidence, and scope calls the detector cannot make (for example whether a webpack-to-Vite move fits this quarter). Only list what this repo's evidence raises; do not carry over caveats from other repos.
- **Not assessed**: what the detector has no coverage for: CI workflow content beyond the gha-ts and security-scanner checks, intl, Dart interop, Playwright and other end-to-end setup.

## Write mode

Use it only when the user asks to put the result in the repo: add or refresh the golden path badge, or record the findings in the repo. Run:

```bash
node <skill-dir>/scripts/assess.mjs . --write
```

It changes two files at the repo root and nothing else:

- `README.md`: adds or replaces a static shields.io badge between `<!-- golden-path-badge:start -->` and `<!-- golden-path-badge:end -->`, under the first `# ` heading or at the top. It creates `README.md` if there is none. Re-runs replace the block, so there is only ever one.
- `GOLDEN_PATH.md`: below 100%, the scored items to fix, grouped by PR group in plan order (check, package, status, evidence, fix), then the open advisory items. The badge links to it. At 100% the badge links to the radar and a `GOLDEN_PATH.md` from an earlier run is deleted.

In write mode, do not also write `golden-path-assessment.md`: `GOLDEN_PATH.md` replaces its scorecard, and both come from the same detector run. Give the plan (step 4), "Needs a human decision" and "Not assessed" in chat instead. `GOLDEN_PATH.md` lists the detector's results as they are; if step 3 moved an item to "Needs a human decision", say so in chat. Leave committing to the user.

## Rules

- `ring` in `checks.json` is what the detector scores. Where it differs from the radar, `radar_ring` holds the radar's ring and `ring_override` the reason, and the detector prints both. The one case today: oxlint is Trial on the radar but Adopt (scored) here. ESLint is Adopt on the radar and `@workiva/eslint-config` is supported, but oxlint is the FEDX target, so ESLint is `behind`, not `avoid`. The report states this once.
- Prettier, biome, madge, vite+, TypeScript 7 (including `@typescript/native` and the `npm:@typescript/typescript6` alias setup) and dev containers are `avoid`: the plan removes them and names the replacement (`references/checks.json` `avoid-list` fix). Each is one row, in the PR group of the work that replaces it: prettier in `4-format`, TypeScript 7 in `6-typescript`, biome and madge in `3-lint`, vite+ and dev containers in `2-toolchain`. For madge that is oxlint `import/no-cycle` for file cycles and project references for package cycles, so no separate cycle tool or CI step is needed.
- Do not recommend enabling `typeIntegrity` before project references exist.
- Project references differ by repo shape. In a multi-package workspace, `@workiva/tsconfig-tools` `sync-references` generates them. In a single-package repo (one `package.json`, such as a library), the root `tsconfig.json` references its own `tsconfig.*.json` files by hand; never recommend `@workiva/tsconfig-tools` or a `sync-references` script there, and the detector reports them as `behind`.
- A `configDependencies` entry is the version only (`"@workiva/pnpm-plugin-config": "3.1.0"`). Do not add a `+sha512-…` integrity suffix: `pnpm-lock.yaml` holds it.
- Do not edit AGENTS.md. Report AGENTS.md drift from the golden path under "Needs a human decision".

## Extending

Add a check by adding an entry to `references/checks.json` and a function with the same `id` in `scripts/assess.mjs`'s `detect` table. Move a tool between rings by editing `ring`; when the scored ring differs from the radar, set `radar_ring` and `ring_override` too.
