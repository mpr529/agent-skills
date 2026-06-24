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

First determine the necessary metadata using the following pnpm command:
```console
$ pnpm view @workiva/pnpm-plugin-config version dist.integrity
version = '<latest version>'
dist.integrity = 'sha512-<hash>'
```

Add the following to the root `pnpm-workspace.yaml`, at the end of the file, based on the version and dist.integrity provided by the above command
```yaml
configDependencies:
  # This can be updated to `'@workiva/pnpm-plugin-config': "<version>+<integrity>"` once CID-21854 is addressed
  '@workiva/pnpm-plugin-config':
      tarball: "https://workivaeast.jfrog.io/workivaeast/api/npm/npm-prod/Workiva/tsconfig/workiva-pnpm-plugin-config-{{version}}.tgz"
      integrity: "{{version}}+{{dist.integrity}}"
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

Do not move `onlyBuiltDependencies`, this setting is removed in pnpm v11 and will be handled by a different step. Simply remove it from `package.json` and `pnpm-workspace.yaml`

## 4. Update dependabot to respect minimumReleaseAge

The npm package-ecosystem should be updated to include a `cooldown` of `1` and exclude workiva deps

* Do not add this if there is not an existing npm package-ecosystem. Assume dependencies are bumped other ways
* Do not change cooldown if its already specified. Skip these package-ecosystems

```yaml
updates:
  - package-ecosystem: npm
    # ...
    cooldown:
      default-days: 1
      exclude: ["@workiva/*"]
```

## 5. Fix `minimumReleaseAge` violations

Run:
```
pnpx zx --install "${CLAUDE_SKILL_DIR}/scripts/update-versions-for-min-release-age.js" --exclude="@workiva/*"
```

## 5. Run `pnpm install`

Run `pnpm clean --lockfile && pnpm install` and handle any errors:

### `x version does not meet the minimumReleaseAge constraint`

The `update-versions-for-min-release-age.js` script only checks direct dependencies, not transitive ones. There's a chance some transitive dependencies will violate the new pnpm settings. For these, add them to the `minimumReleaseAgeExclude` with their version pinned

```
minimumReleaseAgeExclude:
  - '{{depname}}@x.x.x
```

### `[ERR_PNPM_IGNORED_BUILDS]`

If you see this error, `allowBuilds` needs to be updated. 

DO NOT DO THIS. Tell the user that they need to run `pnpm approve-builds` themselves and manually audit the list of dependencies to install. Explain that this is a vitally important step to validate as all of the major supply chain attacks have leveraged these build scripts

Do a quick audit of the dependencies that require auditing, and briefly explain to the user why their lifecycle script exists

## 6. Verify

Run `pnpm install` one final time and confirm it completes without errors.

## Important
- Do not use corepack, simply run `pnpm` install
- Do not add the full integrity hash to `packageManager`
