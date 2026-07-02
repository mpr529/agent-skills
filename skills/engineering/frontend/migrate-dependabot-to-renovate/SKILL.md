---
name: migrate-dependabot-to-renovate
description: Migrate the current repository from dependabot to Renovate
user_invocable: true
metadata:
  author: Fiona Matthews
  version: "1.0"
---

# Migrate to Renovate

Follow these steps in order. Complete each step fully before moving to the next.

## 1. Remove Dependabot configuration

Remove the `.github/dependabot.yml` file from the repository.

## 2. Remove dependabot workflows

Look for and remove the references to the following github actions:

- `Workiva/gha-ts/.github/workflows/update-deps.yaml`
- `Workiva/gha-syncdeps-dart/.github/workflows/syncdeps.yaml`

These are usually found in these workflows:

- `.github/workflows/update-dependencies.yaml`
- `.github/workflows/update-dependencies-node.yaml`

In the above two cases, the entire workflows should be deleted. If dependency update actions are mixed with other concerns, STOP and alter the user to this condition. The user should handle removing the actions from the workflow themselves.

## 3. Add Renovate configuration

Create a `renovate.json` file in the root of the repository with the followin content:

```
{
  "$schema": "https://docs.renovatebot.com/renovate-schema.json",
  "extends": ["github>Workiva/gha-renovate"]
}
```

This must be at the root of the repository itself. Do not place this in /ts folders or at pnpm-workspace roots, which may not be the same thing.

## 4. Add Renovate workflow

### 4.1 Determime the current Renovate version

Use `gh release view -R Workiva/gha-renovate` to determine the latest release version of Renovate. Use this version in step 4.2 below.

### 4.2 Add Renovate workflow

Add a new workflow to `.github/workflows/renovate.yaml` with the following content:

Note that where @v0.0.0 is used, you should replace it with the version determined in step 4.1.

```
name: Renovate
on:
  workflow_dispatch:
  schedule:
    - cron: '0 0 * * 6'

permissions:
  contents: read
  id-token: write
  pull-requests: write

jobs:
  run:
    uses: Workiva/gha-renovate/.github/workflows/renovate.yaml@v0.0.0
```
