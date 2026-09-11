---
name: migrate-gha-setup-credentials
description: Migrate a repository's GitHub Actions workflows to a newer major of Workiva/gha-setup-credentials. Use when a workflow pins an outdated major of gha-setup-credentials, when a run fails with "Unable to get ACTIONS_ID_TOKEN_REQUEST_URL", or when a job fails with "cannot bind to path /tmp/ssh_agent.sock".
metadata:
  author: Edward Weymouth
  version: "2.8"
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

Check first whether someone already opened a migration PR:

```shell
$ gh pr list --repo Workiva/<repo> --search creds --state all --limit 10
```

If one exists, review it instead of opening a second. Also search merged PRs for an earlier
workaround. A repo that already hit the SSH collision may carry a deliberate step order, an
`env:` override, or a `disable-ssh: true` that your deletion makes redundant — or strands.

Sweep the whole repo, not just `.github/`. Teams hide credential steps in
`.github/actions/*/action.yaml`, and a repo folded in from elsewhere can hold a second,
nested `.github/` directory.

```shell
$ grep -rniE 'gha-setup-credentials' --include='*.yml' --include='*.yaml' .
```

A repo may pin several versions at once. Catch all of them.

Commented-out steps count. A commented job cannot run, so nothing proves a change to it, but
step C's verify grep still matches the line. Migrate it in place the same way you would a
live step, and say in the PR that CI does not cover it.
Match on `gha-setup-credentials@v<major>`, never on a full tag.

**Confirm the files can run.** GitHub reads workflows from `<repo root>/.github/workflows/`
only. A workflow at any other path is inert, and migrating it proves nothing. If the only
match sits somewhere else, stop and tell the user.

For each job that has a credential step, record:
- the `run:` steps and what tools they call,
- the other `Workiva/gha-*` actions in the job, **and their order**,
- any `with:` inputs on the credential step,
- the runner.

Also grep `run:` steps for `$UPPER_CASE` variable reads. Under v2 those resolved from the
blanket secret dump. A job that reads one needs a `keys:` step, even where the job's
credential step looked deletable.

A job may use `uses:` at job level to call a reusable workflow instead of listing `steps:`.
Those have no steps of their own to read. Permissions flow from the caller, so the calling
workflow still needs the `id-token: write` grant.

**A called workflow is out of scope, and such a job needs no work from you.** Confirm the
caller grants `id-token: write`, then move on. `gha-dart/.github/workflows/checks.yaml`
carries its own credential steps and its own permissions. The repo-wide sweep in step A
covers your repo, not the actions it calls. Never edit those.

### B. Pin one tag

```shell
$ gh release view --repo Workiva/gha-setup-credentials --json tagName --jq .tagName
```

CICD's own guidance names `v3.0.4`. Use the release lookup anyway — it stays right after the
next release. Use that exact tag on every step you add. A pure-deletion migration adds no step, so the tag
never appears in the diff — that is a normal outcome, not a missed step. Do not mix tags
across the steps you write. The
Workiva `gha-*` actions pin their own internal versions; that is not yours to align.

### C. Verify before you claim success

```shell
$ grep -rniE 'gha-setup-credentials@v2' --include='*.yml' --include='*.yaml' .   # nothing
```

Use the same repo-wide sweep as step A. A `.github/`-only grep returns nothing in a nested
layout whether or not you changed anything, which reads as a false pass.

Parse each file you touched before you push. A deletion made with `sed` can break
indentation in a way that reads fine in a diff:

```shell
$ yq '.jobs | keys' .github/workflows/ci.yaml
```

`yq` is the one parser that has worked on every machine tried so far. `actionlint` is often
absent. `python3 -c "import yaml"` depends on the interpreter — pyenv usually carries PyYAML,
the system Python does not. `ruby` is shadowed by the asdf shim and fails without a
`.tool-versions` entry. Confirm your parser runs before you trust a clean result.

Then open the PR and read CI. CI green is the acceptance test. Do not claim the migration
works before then.

**Read the `on:` block of every file you touched.** A workflow triggered only by `schedule`
or `workflow_dispatch` never runs on your PR.

Check `paths` and `paths-ignore` too. A workflow with `paths-ignore: ['.github/workflows/**']`
is `pull_request`-triggered and still will not run, because workflow files are the only thing
this migration touches. That is systematic, not bad luck. Green PR checks then prove nothing about the
lines you changed. Dispatch it on your branch instead:

```shell
$ gh workflow run <file>.yaml --ref <branch>
```

Check what the workflow does before you dispatch it. Some open PRs, push tags, or update
dependencies as a side effect. Do not dispatch those; say which ones you skipped and why.

A workflow gated on `pull_request: types: [labeled]` is a third case. `gh workflow run`
fails on it with `HTTP 422: Workflow does not have 'workflow_dispatch' trigger`, and the
only way to run it is to apply the label, which may launch integration tests against other
repos. Leave it, and say so.

**A skipped job still reports a green check.** This is the worst false pass in the whole
migration: a check named after the job you edited shows green while your changed line never
executed. Read the conclusion, not the colour. List every changed job that CI did not
actually exercise, and say how you verified it instead.

Three cases break the CI test. Say so plainly rather than claiming success:
- The workflow is inert, so no run can prove the change.
- The workflow does not run on PRs and is unsafe to dispatch.
- The repo reports no Actions checks on a PR. Repos differ in what they run on a draft.
  `Rosie` and `merge-requirements` usually stay pending on drafts. Some repos never report
  them, and `Rosie` may report `pass` mid-run before returning to pending. Do not stop a
  poll loop at the first non-pending state.

---

## v2 → v3

v2 was opt-out: one step pulled every secret and ran every setup routine. v3 is opt-in: each
credential type is a separate sub-action, and the caller declares its own OIDC permission.

**v2 stops working on 30 September 2026.** There is no fallback. Leaving a job on v2 because
you cannot verify it is not an option — every call site must move. Where CI cannot prove a
job, migrate it anyway and say in the PR which jobs went unverified and why.

Reference: [CICD migration guide](https://github.com/Workiva/gha-setup-credentials/blob/master/doc/migration-v2-to-v3.md)
and the [FEDX gha-* story](https://frontend.workiva.dev/developers-story/2026-08-21-gha-setup-creds-v3.html).

### 1. Check the permissions block

v3 does not declare `id-token: write` for you. Without it the job fails with
`Unable to get ACTIONS_ID_TOKEN_REQUEST_URL`.

**Never add a `permissions:` block to a `workflow_call` file that has none.** An absent block
means the called workflow inherits the caller's permissions. A present block means exactly
that set and nothing else, so adding `id-token: write` silently drops `contents: read` and
breaks checkout. Leave those files alone.

For every other workflow: read first, then add only what is missing. A workflow may instead
grant permissions per job, in which case check every job that keeps a credential:

```yaml
permissions:
  contents: read
  id-token: write
```

Keep every permission the workflow already needs, such as `security-events: write` for
`gha-docker-push`.

Do not add `pull-requests: write` for `gha-utils/update-labels` or
`gha-utils/create-or-update-comment`. They authenticate with `FEF_GH_TOKEN`, not the built-in
`GITHUB_TOKEN`, so the workflow permission is not what grants them write access.

### 2. Decide what each job really needs

Delete the v2 step, then add back only what the job's own steps use.

| The job... | Add |
|------------|-----|
| runs `docker build`, `docker pull`, or `docker push` itself | `Workiva/gha-setup-credentials/docker@<tag>` |
| clones over SSH (`git@`, `ssh://`) | `Workiva/gha-setup-credentials/git@<tag>` |
| clones a private repo with `actions/checkout` and a `token:` | nothing — that is HTTPS. Supply the token with `keys:` |
| runs `npm`, `pnpm`, `yarn`, or `bun` directly | `Workiva/gha-setup-credentials/javascript@<tag>`. `package-manager:` changes behaviour only for `yarn` and `yarn-berry`, which write `.yarnrc`; `npm`, `pnpm`, `bun`, and `rush` all share the `.npmrc` path |
| runs `pip` or `uv` directly | `Workiva/gha-setup-credentials/python@<tag>` with `package-manager:` |
| runs `./gradlew`, `gradle`, or `mvn` | usually the main action with `keys:`. Read the build files — see below |
| reads a named secret in a `run:` step | `Workiva/gha-setup-credentials@<tag>` with `keys:` |
| only calls Workiva `gha-*` actions | nothing — see step 3 |
| runs `dart pub` against `pub.workiva.org` | nothing. v2 supplied no pub token either |
| runs `flutter pub get`, `pod update`, or `bundle` | usually nothing. Check `pubspec.lock` for a `git:` or `hosted:` source, and `Podfile.lock` `SPEC REPOS` for anything but `trunk` |

**A sub-action and the main action are not alternatives.** A job may need both. The
sub-actions set up Docker, git, or a package manager; the main action exports named API
tokens. A job that builds an image *and* reads a Jira token needs `docker@` and the main
action with `keys:`. Nothing is set up unless you include the action for it.

**A credential lasts the whole job.** This rule decides most jobs, so apply it before the
table above. A sub-action writes to `GITHUB_ENV` and the home directory, so its effect
persists for every later step in that job. If an earlier `gha-*` action already ran the
sub-action you are about to add, add nothing.

`gha-ts/setup-node` runs `javascript` and a `keys:` step. `gha-dart/setup-dart` runs `git`
and `javascript`. So a job that calls `setup-node` and then runs `pnpm install` in a `run:`
step needs no `javascript` step of your own, even though the table's third row seems to ask
for one.

Adding a redundant step is not harmless. It is a second thing to review, and it goes stale
when the action it duplicates changes.

**A composite action has no job of its own.** Every rule here is scoped to a job, so a
credential step inside `.github/actions/*/action.yaml` needs a different method. Find every
caller:

```shell
$ grep -rn '\./.github/actions/<name>' .github/
```

Analyse each calling job, then take the union of what they need. The composite must satisfy
its neediest caller. A caller already covered by its own `gha-dart/setup-dart` will then hold
a redundant step — accept that. It is the correct outcome, and it is the one case where the
rule against redundant steps does not apply.

**Place a step immediately before its first consumer.** Order matters inside a job. Put the
docker login above `gha-setup-wk` even if the old v2 step sat below it — v2 tolerated the
wrong order, v3 does not. The `javascript` sub-action only writes `.npmrc` and environment
variables, so it may run before `pnpm/action-setup` installs the package manager.

**A pure-deletion diff is a normal result.** Many jobs add nothing back. Do not invent a
defensive step to make the diff look balanced.

In a repo with many call sites, group jobs by archetype first and walk the list once per
archetype, not once per step. `wdesk_ts` has 18 steps and only four archetypes: a
`setup-node` job, a job holding only self-sufficient actions, a `gha-setup-wk` job, and a
docker-build job.

Settle `keys:` once for the whole repo. If nothing in the workflows, `.npmrc`, or build files
references a runbook secret name, no job needs a `keys:` step. Say so and move on.

To prove a job needs nothing, walk this list. All six must hold:

1. No `run:` or `env:` line reads a runbook secret name.
2. Every package source is either public (`pub.dev`, `rubygems.org`, PyPI, Docker Hub) or
   `pub.workiva.org`, which needs no credential. An Artifactory npm registry counts only
   when a Workiva action authenticates it.
3. No `docker build`, `docker pull`, or `docker push`.
4. No SSH remote. A `token:` checkout is HTTPS and does not count.
5. Every `gha-*` action in the job covers itself.
6. No non-Workiva action installs a package manager — `pnpm/action-setup`,
   `actions/setup-node` — ahead of a `run:` step that installs dependencies. That is the
   shape that loses its npm credentials silently.

Then delete the step and add nothing.

**Pick the docker registry from the image, not from habit.** Read the `FROM` lines in every
Dockerfile the job builds, and every `docker pull` in its run steps. The registry in the image
name is the one to log in to.

Two rules stop you from adding logins nobody uses:

- **Count only the stages the build reaches.** BuildKit skips a stage that no later stage
  pulls in with `COPY --from`, and never resolves its image. A login for an orphan stage is
  dead code.
- **An unqualified image needs no Workiva login.** `FROM amazoncorretto:25` resolves to
  `docker.io`, and the runners have no Docker Hub mirror at `docker.workiva.net`.

Read the build log to confirm which images BuildKit actually resolved, then drop the rest.

```yaml
# Dockerfile starts with: FROM dhi.io/nginx:1-alpine-fips-dev
- uses: Workiva/gha-setup-credentials/docker@v3.0.4
  with:
    registry: dhi.io
```

Valid registries: `docker.workiva.net` (default), `drydock.workiva.net`,
`drydock-prod.workiva.net`, `dhi.io`, `mcr.microsoft.com`.

`registry:` accepts a multiline list, so one step can cover several registries:

```yaml
- uses: Workiva/gha-setup-credentials/docker@v3.0.4
  with:
    registry: |
      dhi.io
      drydock-prod.workiva.net
```

Prefer one multiline step. Use separate steps only when the consumers sit far apart in the
job and placing each login next to its consumer reads better.

**Look outside the workflow for who reads a secret.** The `run:` step is often not the
consumer. A JVM repo reads credentials from its build files, so grep `build.gradle`,
`settings.gradle`, and `pom.xml` for `System.getenv`, and treat every `./gradlew` call as
needing whatever you find. In `mobile-bff` only one of four Gradle jobs named the Artifactory
pair in its workflow; all four needed it.

**Read what the build file shells out to, not just the names it reads.** A Gradle task can
invoke a tool that clones over SSH, and nothing in the workflow shows it. In
`zendesk-service`, `fetchIdentityOASSpecs` runs `parsimony`, which defaults to SSH mode and
clones `git@github.com:Workiva/...`, so both Gradle jobs need the `git` sub-action. A tool
pulled as a container image needs a registry login too, even when the equivalent `gha-*`
action would have covered itself.

Grep for `env.` references to runbook secret names as well. If a workflow touches Jira,
GitHub, Confluence, LaunchDarkly, or Sourcegraph, it almost certainly needs the main action.
Common names: `BTR_JIRA_USER`, `BTR_JIRA_TOKEN`, `FEF_GH_TOKEN`, `GITHUB_USER`,
`GITHUB_PASS`, `LD_ACCESS_TOKEN`, `SRC_ACCESS_TOKEN`, `ARTIFACTORY_PRO_USER`,
`ARTIFACTORY_PRO_PASS`, `PIP_INDEX_URL`. Under v2 those resolved from the
blanket dump. Without a `keys:` step they resolve to empty and fail later, inside the step
that uses them, not at the credential step.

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

Two kinds of action need no step before them. The difference decides whether you delete or
replace, so read the column.

| Action | Covers itself | Also covers your later `run:` steps |
|--------|---------------|--------------------------------------|
| `gha-ts/setup-node` | yes | yes — `javascript`, plus `GITHUB_USER` and `GITHUB_PASS` |
| `gha-dart/setup-dart` | yes | yes — `git` and `javascript` |
| `gha-dart/*` (others), `gha-ts/*` (others) | yes | no |
| `gha-utils/*`, `gha-semver-audit/*`, `gha-scip/*` | yes | no |
| `gha-functional-testing/*`, `gha-docker-push` | yes | no |
| `gha-store-artifacts`, `gha-upload-test-reports`, `gha-build-complete` | yes | no |
| `gha-download-components`, `gha-deploy-component`, `gha-setup-k8s`, `gha-parsimony` | yes | no |
| `gha-vault-updater` | yes — it uses the built-in `GITHUB_TOKEN` | no |

`gha-create-pr` is **not** self-sufficient. It takes a token as an input and reads
`FEF_GH_TOKEN` from the environment, so a job calling it needs a `keys:` step. Do not delete
its credential step.

An action in the right-hand column means a later `pnpm` or `git` step in the same job is
already authenticated. An action in the left column only means you do not need a step *for
it*.

This list is version-scoped. An action covers itself only at the tags that meet the minimums
in step 4. Read the action at the tag the repo actually pins, not at master and not from a
local checkout, which may be stale:

```shell
$ gh api -H "Accept: application/vnd.github.raw" \
    "repos/Workiva/gha-ts/contents/setup-node/action.yaml?ref=v1.0.4" | grep -n 'credentials'
```

Mind the spelling. `gha-ts` and `gha-dart` use `action.yaml`; `gha-setup-credentials` and
most node actions use `action.yml`. Guessing wrong returns a 404, not an empty result.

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
  - uses: Workiva/gha-setup-wk@<whatever the repo already pins>
  ```

- Any action not in the table above. List its files first, since both `action.yml` and
  `action.yaml` spellings exist:

  ```shell
  $ gh api "repos/Workiva/<action>/contents/?ref=<tag>" --jq '.[].name'
  ```

  Always pass the tag as `?ref=<tag>` in the path. There is no `--ref` flag.

  A composite action lists its steps, so a `gha-setup-credentials` line is easy to see. A
  node action lists none — its `action.yml` looks credential-free either way. Read `runs:`
  first, because an action may declare `pre`, `main`, and `post` entry points, and the OIDC
  call can live in any of them. Then read each bundle it names:

  ```shell
  $ gh api "repos/Workiva/<action>/contents/dist/index.js?ref=<tag>" --jq .download_url \
      | xargs curl -sL | grep -c getIDToken
  ```

  A non-zero count is weak evidence on its own. Every vendored copy of `@actions/core`
  *exports* `getIDToken` whether the action calls it or not, and the count reflects bundled
  lines, not intent. Confirm with a call site or the Vault host:

  ```shell
  $ grep -oE 'getIDToken\(|ACTIONS_ID_TOKEN_REQUEST_URL|vault[a-z.]*\.workiva' /tmp/bundle.js | sort | uniq -c
  ``` If instead it reads an env
  var, keep a `keys:` step.

  **Recurse.** A composite action with no `gha-setup-credentials` line of its own may still
  cover itself through an action it calls. `gha-dart/create-pub-package` has no credential
  line, yet it is self-sufficient, because it calls `gha-store-artifacts`, which fetches its
  own token. An empty grep is not proof — follow each `uses:` one level down.

  **A `0` is not evidence.** This recipe fails silently in three ways, and every failure
  reads as "this action needs a credential step":
  - An unquoted URL makes zsh fail with `no matches found`; the pipe still runs and prints `0`.
  - The `download_url` carries a short-lived `?token=`. Run in a loop, later fetches return
    empty.
  - A wrong filename or tag 404s.

  Always quote the URL, fetch one action at a time, and check you got a file before you
  trust the count:

  ```shell
  $ url=$(gh api "repos/Workiva/<action>/contents/dist/index.js?ref=<tag>" --jq .download_url)
  $ curl -sL "$url" | tee /tmp/bundle.js | grep -c getIDToken; wc -c < /tmp/bundle.js
  ```

  A byte count in the low hundreds means the fetch failed, whatever the grep said.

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

The minimum applies to the repo tag in any form — a `uses:` step, a sub-action path, or a
reusable workflow reference such as `gha-dart/.github/workflows/checks.yaml@v3.0.7`.

Actions absent from this table have no floor to check. That includes `gha-build-complete`,
`gha-store-artifacts`, `gha-upload-test-reports`, and `gha-functional-testing`. Verify those
with the `dist` grep in step 3 instead.

### 5. Check the runners

Every v3 action reaches Vault, which only Workiva-hosted runners can reach. Any job that
still reaches Vault must use a Workiva runner such as `xs-al2023` or `small-al2023`. A
GitHub-hosted runner fails with `connect ETIMEDOUT`.

The test is whether anything in the job reaches Vault, not whether a credential step
remains. A self-sufficient `gha-*` action still reaches Vault through its own OIDC call, so a
job holding nothing but `gha-build-complete` still needs a Workiva runner. Never downgrade a
runner as part of this migration.

Leave a `ubuntu-latest` job alone if it never touched Vault to begin with, such as a
lint-only job.

Never change a `macos-*` runner label yourself — flag it to a human. Deleting a credential
step from a `macos-*` job is a different matter and is always safe, because it removes a
Vault call rather than adding one.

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
| `unix_listener: cannot bind to path /tmp/ssh_agent.sock: Address already in use` | A v2 step runs before a v3-nesting action such as `gha-dart/setup-dart`. See below. |
| `Unknown credential key: <name>` | A name in `keys:` is wrong. |
| `connect ETIMEDOUT` | The job runs on a GitHub-hosted runner. |
| `ENOTFOUND registry.npmjs.org`, or a 401 or 403 from `workivaeast.jfrog.io` | The job installs a package manager with `actions/setup-node` or `pnpm/action-setup` and has no `javascript` credential source. Without a project `.npmrc` it falls back to the public registry and fails DNS; with one it reaches Artifactory unauthenticated. |
| `unauthorized` on a docker pull | The registry in the docker step does not match the image. |

The SSH collision is one-directional, which is why the order matters. v2 guards only on
`SSH_AUTH_SOCK`; the v3 `git` sub-action guards on `GHA_CREDENTIALS_SSH_CONFIGURED` as well.
So v2 first binds `/tmp/ssh_agent.sock` without setting the v3 variable, and the v3 action
then tries to bind the same path and fails. v3 first sets both variables, and a later v2 step
sees `SSH_AUTH_SOCK` and skips. Deleting the v2 step fixes it either way.

### Known issues

- **Renovate.** v3 is ignored in `gha-renovate`, but the FEDX `gha-*` actions are not.
  Renovate PRs opened during the migration may fail. Rebase them after the PR merges.

### Worked examples

| Repo | File | Shows |
|------|------|-------|
| `Workiva/walkme-proxy-deploy` | [PR #112](https://github.com/Workiva/walkme-proxy-deploy/pull/112) | full v2 → v3 diff: registry choice, step deletion |
| `Workiva/shell` | [PR #826](https://github.com/Workiva/shell/pull/826) | 8 steps deleted, none added, across Dart and TS |
| `Workiva/mobile_qa` | [PR #60](https://github.com/Workiva/mobile_qa/pull/60) | the one-line case: a job left with a single step |
| `Workiva/mobile-bff` | [PR #1936](https://github.com/Workiva/mobile-bff/pull/1936) | the hard case: `keys:` from Gradle config, registry pruning |
| `Workiva/workiva_mobile` | [PR #1334](https://github.com/Workiva/workiva_mobile/pull/1334) | Flutter, a `macos-*` job, and dispatch-only workflows |
| `Workiva/wdesk_ts` | [PR #1526](https://github.com/Workiva/wdesk_ts/pull/1526) | the large case: 18 steps, 9 workflows, four archetypes |
| `Workiva/zendesk-service` | [PR #470](https://github.com/Workiva/zendesk-service/pull/470) | JVM: Gradle shells out to an SSH clone |
| `Workiva/content-management-service` | `.github/workflows/ci.yml` | main action plus `docker` sub-action |
| `Workiva/scim-service` | `.github/workflows/build.yaml` | service build with docker |
| `Workiva/frugal` | `.github/workflows/tag.yaml` | `git` sub-action for SSH |
| `Workiva/unify_ui` | `.github/workflows/dart_ci.yaml` | Dart CI |
