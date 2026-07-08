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
  "@workiva/pnpm-plugin-config": {{version}}+{{dist.integrity}}
```

## 2. Update pnpm version to v11

First determine the latest version of pnpm. Use this version in both `2a.` and `2b.` steps below

```console
$ pnpm view pnpm version
```

### 2a. Update `packageManager` in package.json

Find all `package.json` files targeted by `gha-ts/setup-node` (typically the root `package.json`) and set:

```json
"packageManager": "pnpm@{{version}}"
```

### 2b. Migrate CI workflows to `gha-ts/setup-node` (if applicable)

Search `.github/workflows/` for uses of `actions/setup-node` and `pnpm/action-setup`. If found, replace both steps with a single `Workiva/gha-ts/setup-node` step, which reads both the Node version (from `engines.node`) and pnpm version (from `packageManager`) from `package.json` automatically.

For example, replace:
```yaml
- uses: actions/setup-node@v4.0.2
  with:
    node-version: 20.11.0
- uses: pnpm/action-setup@v3.0.0
  with:
    version: ^10.5.0
```

with:
```yaml
- uses: Workiva/gha-ts/setup-node@{{latest version}}
```

To find the latest version tag, run:
```console
$ gh api repos/Workiva/gha-ts/tags --jq '.[0].name'
```

Skip this step if CI already uses `gha-ts/setup-node`.

### 2c. Update `.tool-versions` (if applicable)

If `.tool-versions` exists and manages pnpm via asdf, update the pnpm line to:
```
pnpm {{version}}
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

Run the following command

```console
$ node --input-type=module --eval "
import { hooks } from './node_modules/.pnpm-config/@workiva/pnpm-plugin-config/pnpmfile.mjs';
const { minimumReleaseAge = 1440 } = hooks.updateConfig({});
const days = Math.ceil(minimumReleaseAge / 1440);
console.log(days);
"
```

The npm package-ecosystem should be updated to include a `cooldown` of the above output number and exclude workiva deps

* Do not add this if there is not an existing npm package-ecosystem. Assume dependencies are bumped other ways

```yaml
updates:
  - package-ecosystem: npm
    # ...
    cooldown:
      default-days: {{result from script}}
      exclude: ["@workiva/*"]
```

## 5. Fix `minimumReleaseAge` violations

Run the following command to retrieve the configured `minimumReleaseAge`

```console
$ node --input-type=module --eval "
import { hooks } from './node_modules/.pnpm-config/@workiva/pnpm-plugin-config/pnpmfile.mjs';
const { minimumReleaseAge = 1440 } = hooks.updateConfig({});
console.log(minimumReleaseAge);
"
```

Then run:
```console
$ pnpx zx --install "${CLAUDE_SKILL_DIR}/scripts/update-versions-for-min-release-age.js" "{{result from script}}" --exclude="@workiva/*"
```

## 5. Run `pnpm install`

Run `pnpm clean --lockfile && pnpm install` and handle any errors:

### `x version does not meet the minimumReleaseAge constraint`

The `update-versions-for-min-release-age.js` script only checks direct dependencies, not transitive ones. There's a chance some transitive dependencies will violate the new pnpm settings. For these, add them to the `minimumReleaseAgeExclude` with their version pinned

```yaml
minimumReleaseAgeExclude:
  - '{{depname}}@x.x.x
```

### `[ERR_PNPM_IGNORED_BUILDS]`

If you see this error, `allowBuilds` needs to be updated. 

Run the following command

```console
$ node --input-type=module --eval "
import { hooks } from './node_modules/.pnpm-config/@workiva/pnpm-plugin-config/pnpmfile.mjs';
const { allowBuilds } = hooks.updateConfig({});
console.log(Object.keys(allowBuilds).join('\n'));
"
```

For each of the packages in the output, remove them from the `pnpm-workspace.yaml` `allowBuilds` field

DO NOT RUN `pnpm approve-build`. Tell the user that they need to run it themselves and manually audit the list of dependencies to install. Explain that this is a vitally important step to validate as all of the major supply chain attacks have leveraged these build scripts

Finally, do a quick audit of the dependencies that require auditing, and briefly explain to the user why their lifecycle script exists

## Important
- Do not use corepack, simply run `pnpm` install
- Do not add the full integrity hash to `packageManager`
- Never add a `@workiva/` dependency to minimumReleaseAgeExclude. If this is a _requirement_ tell the user that they should reach out to #support-frontend-dx
