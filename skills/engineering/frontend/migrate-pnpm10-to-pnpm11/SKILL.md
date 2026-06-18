---
name: migrate-pnpm10-to-pnpm11
description: Migrate the current repository to pnpm v11
user_invocable: true
metadata:
  author: Matthew Nitschke
  version: "1.0"
---

# Migrate to pnpm v11

Follow these steps in order. Complete each step fully before moving to the next.

## 1. Adopt `@workiva/pnpm-plugin-config`

Run:
```
pnpm add --config @workiva/pnpm-plugin-config
```

## 2. Update pnpm version to v11

### 2a. Update `packageManager` in package.json

Find all `package.json` files targeted by `gha-ts/setup-node` (typically the root `package.json`) and set:

```json
"packageManager": "pnpm@11.7.0"
```

### 2b. Update `.tool-versions` (if applicable)

If `.tool-versions` exists and manages pnpm via asdf, update the pnpm line to:
```
pnpm 11.7.0
```

## 3. Migrate `"pnpm"` config from `package.json` to `pnpm-workspace.yaml`

If `package.json` contains a `"pnpm"` key (e.g. `pnpm.overrides`, `pnpm.peerDependencyRules`, `pnpm.patchedDependencies`, etc.), move those settings into `pnpm-workspace.yaml` under the equivalent keys, then remove the `"pnpm"` key from `package.json`.

For example, `package.json`:
```json
{
  "pnpm": {
    "overrides": { "foo": "^2.0.0" },
    "peerDependencyRules": { "ignoreMissing": ["bar"] }
  }
}
```

becomes in `pnpm-workspace.yaml`:
```yaml
overrides:
  foo: "^2.0.0"
peerDependencyRules:
  ignoreMissing:
    - bar
```

## 4. Run `pnpm install`

Run `pnpm install` and handle any errors:

### `minimumReleaseAge` violations

If you see output stating some versions do not meet the `minimumReleaseAge` constraint, it means dependencies violate `minReleaseAge: 1440`. **Downgrade the offending dependency to an older version** rather than writing custom `minimumReleaseAgeExclude` entries. Only add exclusions if absolutely vital — and even then, it's probably better to just wait a day.

### `[ERR_PNPM_IGNORED_BUILDS]`

If you see this error, `allowBuilds` isn't set correctly. Run:
```
pnpm approve-builds
```
Follow the prompts to approve the dependency builds, then re-run `pnpm install`.

## 5. Verify

Run `pnpm install` one final time and confirm it completes without errors.

## 6. Update dependabot to respect minimumReleaseAge

the npm package-ecosystem should be updated to include a `cooldown` of `1` and exclude workiva deps

```yaml
updates:
  - package-ecosystem: npm
    # ...
    cooldown:
      default-days: 1
      exclude: ["@workiva/*"]
```
