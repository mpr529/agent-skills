---
name: golden-path-assessment
description: >-
  Assess a Workiva frontend repo against the golden path (the Adopt ring of
  radar.frontend.workiva.dev plus FEDX ecosystem version targets) and produce a
  scored report and an ordered PR plan to close the gaps. Use when asked how far a
  repo is from the golden path, what to migrate next, or to plan a golden path
  alignment. Orchestrates the migrate-* skills; does not change code itself.
  Use align-golden-path instead to sync AGENTS.md.
metadata:
  owner: FEDX
  version: "0.1.0"
---

# Golden Path Assessment

Assess, then plan. Never edit the target repo's source in this skill.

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
4. **Plan.** Group the remaining gaps by `pr_group` and order by group number (lowest risk first; formatter after linter so diffs stay readable; tsconfig last). Within a group, order by dependency: for example a repo not yet on pnpm adopts pnpm before adding `@workiva/pnpm-plugin-config`, which is a pnpm feature. For each group give: the gaps, the hand-off skill from `pr_groups[group].skills` (name a missing skill as a gap instead of improvising), risk, and effort. Do not fix a fixed PR count; merge small groups, split large ones, per repo.
5. **Report.** Write `golden-path-assessment.md` in the repo root (uncommitted) with the sections below.

## Report format

- **Score**: the detector's percent and its `Scored:` / `Advisory:` counts, copied as printed, plus the targets date. Adopt and Avoid checks are scored; Trial and convention checks are advisory and never lower the score. Do not recount rows yourself.
- **Scorecard**: table of check, package, status, evidence.
- **Plan**: ordered PRs as described in step 4.
- **Needs a human decision**: repo-specific overrides, ambiguous evidence, and scope calls the detector cannot make (for example whether a webpack-to-Vite move fits this quarter). Only list what this repo's evidence raises; do not carry over caveats from other repos.
- **Not assessed**: checks the detector has no coverage for (CI workflows, intl, Dart interop).

## Rules

- `ring_override` in `checks.json` wins over the radar. oxlint is Adopt here although the radar says Trial; the report states this once.
- ESLint with `@workiva/eslint-config` is `behind`, not `avoid`. Prettier, biome, madge, vite+, TypeScript 7 and dev containers are `avoid`: the plan removes them and names the replacement (`references/checks.json` `avoid-list` fix). For madge that is oxlint `import/no-cycle` for file cycles and project references for package cycles, so no separate cycle tool or CI step is needed.
- Do not recommend enabling `typeIntegrity` before project references exist.
- Hand off to `align-golden-path` for AGENTS.md drift; do not edit AGENTS.md here.

## Extending

Add a check by adding an entry to `references/checks.json` and a function with the same `id` in `scripts/assess.mjs`'s `detect` table. Move a tool between rings by editing `ring` or `ring_override`.
