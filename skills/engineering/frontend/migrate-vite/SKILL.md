---
name: migrate-vite
description: >-
  Detect the current Vite version in a project and plan a safe, step-by-step
  migration to the latest major version. Handles monorepos with mixed versions.
  Migrates one major version at a time to reduce risk. Use when upgrading Vite,
  checking if a project is on the latest Vite, or asking "how do I get from
  Vite X to latest", even if the current or target version isn't specified.
metadata:
  author: Edward Weymouth
  version: "0.1"
---

# Migrate Vite

This skill guides a safe upgrade of Vite to the latest stable major version. It works regardless of which version the project is currently on, and it migrates one major version at a time to keep diffs reviewable and risks contained.

## Step 1: Detect the current version

Scan every `package.json` in the project (including workspaces) for the `vite` dependency. Note:
- The version string (e.g. `^7.0.0` → major version 7)
- Whether it appears in `dependencies`, `devDependencies`, or `peerDependencies`
- If different packages in a monorepo have different versions, surface that now — it needs to be resolved before migrating

```bash
grep -r '"vite"' --include="package.json" --exclude-dir=.claude .
```

If the project uses a `pnpm-workspace.yaml` or `package.json` workspaces field, check all workspace packages.

**pnpm catalog support:** If the version string is `"catalog:"` or `"catalog:<name>"`, the actual version is in `pnpm-workspace.yaml` under the `catalog:` (or named catalog) block. Read that file and resolve the real version before continuing.

```bash
grep -A1 '"vite"' pnpm-workspace.yaml
```

When bumping versions later, any package that uses `"catalog:"` must have its version updated in `pnpm-workspace.yaml` — not in the individual `package.json`.

**Partial migration detection:** While reading `pnpm-workspace.yaml`, also scan for packages that appear in both their old and new form for any planned migration hop — for example, both `babel-plugin-formatjs` and `@formatjs/unplugin` present simultaneously. If you see this, note it in the plan: the migration may be partially done, and the execution step should verify which form is actually wired up in the config files before acting.

## Step 2: Determine the target version

Check the latest stable Vite version. On pnpm projects (the common case at Workiva), `npm` may not be in PATH — use `pnpm view` instead:

```bash
pnpm view vite version
# or, if pnpm is unavailable:
npm view vite version
```

If both fail (no network / private registry), ask the user which version they want to target. The default goal is always the latest stable major.

## Step 3: Plan the migration path

Vite follows semantic versioning and breaking changes are typically major-version-only. Skipping major versions (e.g., 5 → 8 directly) risks missing intermediate breaking changes that compound in unexpected ways. Plan one hop at a time.

For each planned hop, skim the corresponding reference file and make a judgment about how disruptive the changes are:
- **Low disruption** (mostly dependency bumps, minor config tweaks) → suggest doing it as a single PR
- **High disruption** (architectural changes, widespread config rewrites, many breaking changes) → suggest a separate branch per hop so each can be reviewed and merged independently

Present the plan to the user before doing anything, including your branching recommendation:

```
Current: Vite 6
Target: Vite 8 (latest)

Migration plan:
  Hop 1: Vite 6 → 7  — moderate changes (Node upgrade, Sass API, browser targets)
          Recommendation: single PR
  Hop 2: Vite 7 → 8  — significant changes (Rolldown/Oxc replaces esbuild, formatjs rewrite)
          Recommendation: separate branch — this one has more moving parts

Ready to start with Hop 1, or would you like to adjust the plan?
```

The user may want to do one hop at a time with manual review between hops, or batch everything into one branch. Follow their lead. If they haven't expressed a preference, suggest doing one hop at a time and checking in after each.

If the project is already on the latest major version, say so and stop.

## Step 4: Execute each migration hop

For each hop in the plan:

1. Read the corresponding reference file for that version jump (see the **Reference files** section below for the full list).

2. Follow the steps in that reference file exactly.

3. Before running install, check `pnpm-workspace.yaml` for an `overrides:` block with local path references (e.g. `"link:../some-local-path"`). These are developer-local overrides that will fail on a CI machine or fresh clone — flag them to the user before proceeding rather than letting `pnpm install` fail silently.

4. After applying the changes, run the verification steps from the reference file:
   ```bash
   pnpm install
   pnpm build
   pnpm test
   ```

5. If verification passes, tell the user and move on to the next hop. If it fails, stop and surface the error — don't silently skip ahead.

## Step 5: Pre-commit lockfile check

Before committing, verify the lockfile is clean for CI:

```bash
grep -r 'link:' pnpm-lock.yaml | head -5
```

If any `link:` entries appear (e.g. `link:../some-local-path`), the lockfile was generated with a local dev override active. CI won't have that path and the linked package will silently not be installed — causing `Cannot find module` errors that pass locally but fail in CI.

To fix: remove the `overrides:` block from `pnpm-workspace.yaml`, run `pnpm install` to regenerate the lockfile from the registry, then verify and commit the clean lockfile.

## Step 6: Wrap up

After all hops complete successfully:
- Summarize what changed across each hop
- Remind the user to run their full test suite and smoke-test the app
- Note any manual steps that couldn't be automated (codemods, config flags, etc.)

---

## Reference files

Reference files cover Vite 6 through 8 (the versions in active use at Workiva). If the project is on Vite 5 or older, fetch the relevant official migration guides from `https://vite.dev/guide/migration.html` and summarize the key steps before proceeding.

- `references/v6-to-v7.md` — Vite 6 → 7 migration steps
- `references/v7-to-v8.md` — Vite 7 → 8 migration steps (includes Workiva-specific formatjs changes)

---

## Notes on monorepos

In a pnpm monorepo, `vite` may appear in multiple `package.json` files. Apply the migration to all of them. It's fine to bump all packages to the new version in a single commit — there's no need to migrate packages one at a time within the same major hop.

If the monorepo has a root `package.json` that pins `vite` as a direct dependency alongside workspace packages that also reference it, update all of them together to avoid version conflicts.
