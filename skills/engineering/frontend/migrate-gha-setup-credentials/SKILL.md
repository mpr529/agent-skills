---
name: migrate-gha-setup-credentials
description: Migrate a repository's GitHub Actions workflows to a newer major of Workiva/gha-setup-credentials. Use when a workflow pins an outdated major of gha-setup-credentials, when a run fails with "Unable to get ACTIONS_ID_TOKEN_REQUEST_URL", or when a job fails with "cannot bind to path /tmp/ssh_agent.sock".
metadata:
  author: Edward Weymouth
  version: "2.0"
---

# Migrate gha-setup-credentials

`Workiva/gha-setup-credentials` provides CI credentials from Vault. Each major changes how a
workflow asks for them. This skill migrates a repository from one major to the next.

## Pick your migration

| Repo pins | Target | Go to |
|-----------|--------|-------|
| `@v2.x` | v3 | [v2 → v3](#v2--v3) |

If the repo pins a major this skill does not cover yet, stop and tell the user. Do not guess
the new shape from the action's source.

## Steps that apply to any major

### A. Find every call site

Search workflows **and** composite actions. Teams hide credential steps in
`.github/actions/*/action.yaml`.

```shell
$ grep -rniE 'gha-setup-credentials' .github/
```

A repo may pin several versions at once, including in commented-out steps. Catch all of them.

For each job that has a credential step, record:
- the `run:` steps and what tools they call,
- the other `Workiva/gha-*` actions in the job,
- any `with:` inputs on the credential step,
- the runner.

### B. Pin one tag

```shell
$ gh release view --repo Workiva/gha-setup-credentials --json tagName --jq .tagName
```

Use that exact tag on every step you add. Do not mix tags in one repo.

### C. Verify before you claim success

```shell
$ grep -rn 'gha-setup-credentials@v<old major>' .github/    # must return nothing
```

Then open the PR and read CI. CI green is the acceptance test. Do not claim the migration
works before then.

---

## v2 → v3

v2 was opt-out: one step pulled every secret and ran every setup routine. v3 is opt-in: each
credential type is a separate sub-action, and the caller declares its own OIDC permission.

Reference: [CICD migration guide](https://github.com/Workiva/gha-setup-credentials/blob/master/doc/migration-v2-to-v3.md)
and the [FEDX gha-* story](https://frontend.workiva.dev/developers-story/2026-08-21-gha-setup-creds-v3.html).

### 1. Check the permissions block

v3 does not declare `id-token: write` for you. Without it the job fails with
`Unable to get ACTIONS_ID_TOKEN_REQUEST_URL`.

Many workflows already have the block. Read first, then add only what is missing:

```yaml
permissions:
  contents: read
  id-token: write
```

Keep every permission the workflow already needs, such as `security-events: write` for
`gha-docker-push` or `pull-requests: write` for label actions.

### 2. Decide what each job really needs

Delete the v2 step, then add back only what the job's own steps use.

| The job... | Add |
|------------|-----|
| runs `docker build`, `docker pull`, or `docker push` itself | `Workiva/gha-setup-credentials/docker@<tag>` |
| clones a private repo, or runs `git` over SSH | `Workiva/gha-setup-credentials/git@<tag>` |
| runs `npm`, `pnpm`, `yarn`, or `bun` directly | `Workiva/gha-setup-credentials/javascript@<tag>` with `package-manager:` |
| runs `pip` or `uv` directly | `Workiva/gha-setup-credentials/python@<tag>` with `package-manager:` |
| reads a named secret in a `run:` step | `Workiva/gha-setup-credentials@<tag>` with `keys:` |
| only calls Workiva `gha-*` actions | nothing — see step 3 |

**Pick the docker registry from the image, not from habit.** Read the `FROM` lines in every
Dockerfile the job builds, and every `docker pull` in its run steps. The registry in the image
name is the one to log in to.

```yaml
# Dockerfile starts with: FROM dhi.io/nginx:1-alpine-fips-dev
- uses: Workiva/gha-setup-credentials/docker@v3.0.4
  with:
    registry: dhi.io
```

Valid registries: `docker.workiva.net` (default), `drydock.workiva.net`,
`drydock-prod.workiva.net`, `dhi.io`, `mcr.microsoft.com`. A job that pulls from two
registries needs one step per registry.

For `keys:`, list only the variables the job reads. An unknown name fails the step at once.
Valid names: [credential rotation runbook](https://github.com/Workiva/github-actions-secrets/blob/master/docs/credential-rotation-runbook.md#organization-level-secrets-table).

```yaml
- uses: Workiva/gha-setup-credentials@v3.0.4
  with:
    keys: |
      FEF_GH_TOKEN
```

### 3. Delete steps that are now redundant

Most Workiva actions fetch their own credentials through OIDC. A credential step before them
is not needed and can break the job.

Confirmed self-sufficient — they need only the `permissions` block:
`gha-dart/*`, `gha-ts/*`, `gha-utils/*`, `gha-semver-audit/*`, `gha-scip/*`,
`gha-functional-testing/*`, `gha-docker-push`, `gha-store-artifacts`,
`gha-upload-test-reports`, `gha-build-complete`.

```diff
   steps:
-    - uses: Workiva/gha-setup-credentials@v2.1.19
     - uses: actions/checkout@v7
     - uses: Workiva/gha-ts/setup-node@v1.0.5
```

Two exceptions:

- **`gha-setup-wk`** runs `docker pull drydock-prod.workiva.net/workiva/wk:latest-release`.
  Keep a docker step before it:

  ```yaml
  - uses: Workiva/gha-setup-credentials/docker@v3.0.4
    with:
      registry: drydock-prod.workiva.net
  - uses: Workiva/gha-setup-wk@v1.0.35
  ```

- Any action not in the list above. Read its `action.yml` or `action.yaml` — note that both
  spellings exist. If it calls `gha-setup-credentials` itself, drop your step. If it reads an
  env var, keep a `keys:` step.

### 4. Check the FEDX action versions

These must be at or above the listed version to work with v3:

| Action | Minimum |
|--------|---------|
| `gha-dart` | `v3.0.1` |
| `gha-ts` | `v1.0.1` |
| `gha-semver-audit` | `v3.0.0` |
| `gha-scip` | `v1.0.0` |
| `gha-utils` | `v1.0.0` |

Bump any that fall below. Leave the rest alone — an unrelated bump widens the review.

### 5. Check the runners

Every v3 action reaches Vault, which only Workiva-hosted runners can reach. Any job with a
credential step must use a Workiva runner such as `xs-al2023` or `small-al2023`. A
GitHub-hosted runner fails with `connect ETIMEDOUT`. Flag `macos-*` jobs to a human rather
than changing them yourself.

### 6. Remove the dead inputs

These v2 inputs no longer exist. Delete them, and apply the replacement from step 2.

`vault-url`, `vault-env`, `disable-npm-creds`, `disable-ssh`, `ssh-path`,
`known-hosts-content`, `git-ssh-key`, `docker-user`, `docker-pass`, `drydock-user`,
`drydock-pass`, `drydock-prod-user`, `drydock-prod-pass`, `workivadev-docker-username`,
`workivadev-docker-pass`, `mcr-docker-username`, `mcr-docker-pass`, `npmrc`,
`node-auth-token`, `sourcegraph-endpoint`, `js-package-manager`.

`disable-ssh: true` means the job never needed SSH. Add nothing in its place.

### 7. Read the CI failures

| Error | Cause |
|-------|-------|
| `Unable to get ACTIONS_ID_TOKEN_REQUEST_URL` | The `permissions` block is missing. |
| `ssh_agent.sock: Address already in use` | A v2 step still runs before `gha-dart`. |
| `Unknown credential key: <name>` | A name in `keys:` is wrong. |
| `connect ETIMEDOUT` | The job runs on a GitHub-hosted runner. |
| `unauthorized` on a docker pull | The registry in the docker step does not match the image. |

### Known issues

- **Renovate.** v3 is ignored in `gha-renovate`, but the FEDX `gha-*` actions are not.
  Renovate PRs opened during the migration may fail. Rebase them after the PR merges.

### Worked examples

| Repo | File | Shows |
|------|------|-------|
| `Workiva/walkme-proxy-deploy` | [PR #112](https://github.com/Workiva/walkme-proxy-deploy/pull/112) | full v2 → v3 diff: registry choice, step deletion |
| `Workiva/content-management-service` | `.github/workflows/ci.yml` | main action plus `docker` sub-action |
| `Workiva/scim-service` | `.github/workflows/build.yaml` | service build with docker |
| `Workiva/frugal` | `.github/workflows/tag.yaml` | `git` sub-action for SSH |
| `Workiva/unify_ui` | `.github/workflows/dart_ci.yaml` | Dart CI |
