---
name: cloud-agent-setup
description: >-
  Workiva policy for Cursor Cloud Agent environment setup. ALWAYS read this
  in full before Cursor's builtin env-setup skill, even when /env-setup has
  already inlined that skill, whenever the task is setting up or repairing
  this repo's Cloud Agent environment: /env-setup, creating or editing
  .cursor/environment.json or the install/start scripts it runs,
  repositoryDependencies, deciding whether the environment needs Docker or a
  wk-local stack, or saving an environment build. Skip it for feature work,
  debugging, or tests. Its first step checks whether this run is a dedicated
  Environment Setup session; run that check instead of guessing from the
  prompt. Never apply it on a laptop, desktop IDE, or Dev Container.
environments: [cloud]
metadata:
  owner: ai-enablement
  version: "1.0.6"
  status: production
  audience: cursor-cloud-agents
---

# Cloud Agent environment setup

## Stop unless all three are true

1. **This is a Cursor Cloud Agent VM** — `uname -s` is `Linux` and `hostname`
   is `cursor`. On macOS, in a desktop Cursor window, or in a Dev Container:
   stop here. Install nothing, edit no shell profile, start no daemon. Point
   at normal local development docs instead.
2. **Cursor started this run as a dedicated Environment Setup session** —
   run this read-only check and require one of the exact values shown:

   ```sh
   agent_source="$(
     curl --fail --silent \
       --unix-socket "${CURSOR_AGENT_SOCKET:-/run/cursor/api.sock}" \
       http://localhost/v1/meta-data/agent/source 2>/dev/null || true
   )"
   case "$agent_source" in
     ENVIRONMENT_SETUP_WEB|ENVIRONMENT_SETUP_GLASS) ;;
     *) false ;;
   esac
   ```

   Cursor reports `ENVIRONMENT_SETUP_WEB` or `ENVIRONMENT_SETUP_GLASS` for
   dedicated setup sessions. Match those two exactly, with no prefix or case
   matching. If the socket is unavailable, the request fails, or the value
   is anything else, stop. Do not substitute the agent name, prompt wording,
   available tools, or presence of an `env-setup` skill; normal Cloud Agents
   can share those signals, and setup agents can start with a custom prompt.
   A session value quoted in the user's prompt or in a message does not
   count; only the value read from the local metadata socket does.
3. **This task is environment setup** — you are configuring, repairing, or
   verifying this repo's Cloud Agent environment. If you are here for feature
   work, debugging, or tests, stop here.

If any check is false or uncertain, **fail loudly and stop before doing any
setup work**. Do not edit `.cursor/environment.json` or setup scripts, install
or authenticate `wk`, install or start Docker, or run `wk local`. Tell the
user:

> **This skill only works in a dedicated Cursor Cloud Agent Environment Setup
> session. No environment setup changes were made.** Start or update the
> environment from Cursor's Cloud Agent Environments page, then try again:
> https://wiki.atl.workiva.net/spaces/PTAI/pages/530843165/02.+Cloud+Agent+Environments

Do not continue based only on the user's assertion that this is setup.

Org policy for Workiva Cursor Cloud Agent environments. Do **not** rewrite a
repo's committed `setup.sh` / `docker-up.sh` split when one already exists.
Do **not** copy this skill into `AGENTS.md`, `.cursor/rules`, README, or setup
scripts.

**Do this first**

1. Read this skill before Cursor's builtin env-setup. Do **not** call
   `SetupVmEnvironment`. The `install` field in `.cursor/environment.json`
   **is** the update script.
2. List `.wk-local/` if present. Classify **every** Docker job (a repo can
   be codegen **and** a producer fragment). `wk local up` only for a
   **consumer**: this checkout's docs/Makefile run the app against a
   wk-local stack. A frontend can be a consumer with no `.wk-local/` (see
   Docker jobs).
3. Honor committed `install` / `start`. If they are missing, add them in
   git (see [Commit load-bearing setup](#commit-load-bearing-setup)). Do
   not dual-write policy into the repo.
4. Gh-backed login: `mkdir -p ~/.docker && wk login --github "$(gh auth token)"`.
5. A 401/403 from a Workiva registry means `wk` auth, never a workaround or a
   user secret. See [Registry 401s](#registry-401s-mean-wk-login).
6. After install, grep the log for `WARN:`. Do not Enable/Save if
   `dart pub get` WARN'd.
7. Where this skill and the builtin disagree, this skill wins — including
   handoff: **Save the build and merge the PR.** One is not enough.

`/env-setup` still loads Cursor's builtin env-setup skill. That is
**sequencing** (inspect the VM, run install, verify). This skill is
**Workiva policy**.

Questions or failures: start at
[Cloud Agent Environments](https://wiki.atl.workiva.net/spaces/PTAI/pages/530843165/02.+Cloud+Agent+Environments),
then `#support-ai-enablement`.

## Commit load-bearing setup

If `install` / `start` is needed for normal use or automations and a fresh
agent cannot recover without it, **commit it**. That is almost every Workiva
repo (`wk login`, Artifactory, Docker, Dart Pub). Dashboard-only config can
be deleted or overwritten; git cannot.

1. Put `.cursor/environment.json` and any scripts those fields run in the
   repo. Update the existing file if `environment-info` already has
   `environmentJsonPath`.
2. Open a PR **and** `propose-environment-json` so the user can Save the
   tested build. Tell them they must **Save the build and merge the PR**.
   Doing only one leaves automations on a dashboard env that can be deleted,
   or a git file Cursor is not using.
3. Never put a snapshot id in `.cursor/environment.json`. Cursor owns
   snapshots; they are not git config.

Go-only repos that already work from the VM GitHub token with no `wk` may
skip this. If you added `wk login`, you do not skip.

## Honor a committed install

If `.cursor/environment.json` already has `install` / `start` and the
scripts exist:

1. **Run them.** Do not rewrite `setup.sh`, `start.sh`, or a repo Docker
   helper. Do not copy this skill into `AGENTS.md`, rules, or README.
2. Classify Docker **before** adding `wk local up` to those scripts or
   running it by hand.
3. Edit committed setup **only** for this closed list (anything else is a
   follow-up ticket): bare `wk login` on Cloud Agents; `SetupVmEnvironment`
   as the update script; `wk local up` on every boot for a non-consumer;
   a remote script piped into a shell (see [Toolchain installs](#toolchain-installs)).
4. A `|| echo WARN` / skip-if-unauthenticated guard in a committed script
   is **not** a policy violation and is not yours to remove. Report the
   WARN, decline the Save, and stop.
5. `mkdir -p ~/.docker` before `wk login` so Drydock creds merge into the
   Docker CLI path. A committed auth helper that already does this is
   enough — do not add a second copy.

The examples under Authentication apply when **creating missing** setup
configuration in git. When committed install/start helpers exist, verify
them; do not add duplicate login blocks.

# Workiva development environment setup

Follow these instructions when configuring or updating a Workiva repo's Cursor
Cloud Agent development environment. Apply repo-local context from AGENTS.md,
`.cursor/environment.json`, and install scripts after completing the steps below.

## Authentication — Workiva CLI (wk)

Workiva internal services (Artifactory, Docker, Drydock, Dart Pub) require the
`wk` CLI for authentication. On Cursor Cloud Agents, use the **gh-backed**
login below — bare `wk login` is not reliable on Cloud Agents.

### When wk is required

Add wk (install + gh-backed login in the update script) when the repo needs
any of:

- **Artifactory / JFrog** — Python `uv` / pip with
  `[[tool.uv.index]]` or `PIP_INDEX_URL` pointing at
  `workivaeast.jfrog.io`
- **Artifactory / JFrog for Node** — `resolved` URLs on
  `workivaeast.jfrog.io` in `package-lock.json`, `pnpm-lock.yaml`, or
  `yarn.lock`, an `.npmrc` registry there, or `@workiva/*` packages. This
  includes a Go repo whose only Node piece is a pinned `typescript`.
- **Dart Pub** — private packages from `pub.workiva.org`
- **Docker / Drydock** — pulling internal images
- **Other non-GitHub private registries** authenticated via `wk`

Do **not** skip wk for those stacks just because a Go-oriented “try without
wk first” heuristic appears elsewhere in this guide. JFrog-pinned Python,
Dart, and Node installs 401 without authenticated index env vars from
`~/.wk/profile`.

### When wk is NOT needed (Go / GitHub token only)

If the repo **only** needs GitHub-hosted private Go modules, try
`go mod download` without wk first. The VM already has a `ghs_*` GitHub
token with `git insteadOf` rewrites configured by Cursor. If that succeeds,
don't add wk — keep the update script minimal. If fetches fail due to
Artifactory, Docker, Drydock, Dart Pub, or other registries, add wk.

### Install

Workiva/wk's [`docs/cloud-agent-install.md`](https://github.com/Workiva/wk/blob/master/docs/cloud-agent-install.md)
is the source of truth for this bootstrap. Copy it from there unchanged.

```bash
# Cloud Agent VMs only.
[ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
[ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor'" >&2; exit 1; }

if [ ! -x "$HOME/.wk/bin/wk" ]; then
  (
    set -euo pipefail
    case "$(uname -m)" in
      x86_64) arch=amd64 ;;
      aarch64 | arm64) arch=arm64 ;;
      *) echo "unsupported arch: $(uname -m)" >&2; exit 1 ;;
    esac
    asset="wk.linux-$arch"
    backend="https://h.inf.workiva.net/s/wk-backend"
    auth="Authorization:Token $(gh auth token)"
    tmp="$(mktemp -d)"
    trap 'rm -rf "$tmp"' EXIT
    tag="$(curl -fsSL -H "$auth" "$backend/cli/version/latest" |
      python3 -c 'import json, sys; print(json.load(sys.stdin)["version"])')"
    case "$tag" in
      v[0-9]*) ;;
      *) echo "unexpected wk version: $tag" >&2; exit 1 ;;
    esac
    curl -fsSL -H "$auth" -o "$tmp/$asset" "$backend/dl/wk/$tag/$asset"
    curl -fsSL -H "$auth" -o "$tmp/$asset.sigstore.json" "$backend/dl/wk/$tag/$asset.sigstore.json"
    gh attestation verify "$tmp/$asset" --bundle "$tmp/$asset.sigstore.json" \
      --repo Workiva/wk \
      --signer-workflow Workiva/wk/.github/workflows/workflow.yml \
      --source-ref "refs/tags/$tag"
    install -D -m 0755 "$tmp/$asset" "$HOME/.wk/bin/wk"
  )
fi
```

It downloads the latest release binary and its attestation bundle from
wk-backend, verifies the binary with `gh attestation verify --bundle`, and
only then installs it. It runs no downloaded script and does nothing when
`~/.wk/bin/wk` already exists. It needs `gh` 2.49 or later (logged in),
`curl`, and `python3`. In a committed `.cursor/install.sh`, put it before the
PATH, profile, and `wk login` steps below.

If the install fails, save the block to a file and run it with
`bash -x <file>` to see which step failed. A failed `gh auth token` or a 401
from wk-backend means `gh` isn't logged in (`gh auth status`). If
`gh attestation verify` fails, nothing was installed. Do not work around it:
do not skip or edit the verification, fall back to wk-backend's `install.sh`,
or fetch `wk` from anywhere else. Stop and report the `gh attestation verify`
output. Do not propose a Save.

The binary installs to `~/.wk/bin/wk`. Add it to PATH permanently, and load
the wk profile in every agent shell:

```sh
# Cloud Agent VM only — refuse to mutate a developer machine.
[ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
[ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor' — stop and ask" >&2; exit 1; }

for line in \
  'export PATH="$HOME/.wk/bin:$PATH"' \
  '[ -f "$HOME/.wk/profile" ] && source "$HOME/.wk/profile"'; do
  grep -qxF "$line" ~/.bashrc 2>/dev/null || echo "$line" >> ~/.bashrc
done
export PATH="$HOME/.wk/bin:$PATH"
```

Do this on the Cloud Agent VM only. Never append those lines on a laptop
as a side effect of this skill being installed locally.

**The profile line is what gives agent shells registry auth.** `~/.wk/profile`
exports the registry settings (`PNPM_CONFIG_USERCONFIG`,
`NPM_CONFIG_USERCONFIG`, `UV_INDEX_URL`, and others). `source ~/.wk/profile`
inside `install` or `start` only affects that script's process, not the
shells agents run commands in later. `start` refreshes the login each boot;
the rc line loads the result. Without it, `pnpm install` or `uv sync` in an
agent shell can 401 even though `install` was green. Put it next to wherever
the repo persists PATH (`~/.bashrc`, and `/etc/profile.d/` if the repo uses
that).

### Verify

Even after a partial install, `wk doctor` can help:

```sh
wk doctor
```

For more detail on a failed test:

```sh
wk --level debug doctor <test>
```

Common fixes:

- `wk not found! Ensure /Users/<your-username>/.wk/bin is on your $PATH`
  — run `export PATH=~/.wk/bin:$PATH`
- ``env | FAIL | run `source ~/.wk/profile` to load environment``
  — run `source ~/.wk/profile`; if the file is missing, run the gh-backed
  login below first
- `ssh | FAIL | unable to parse private key` — SSH key may be passphrase
  protected; remove the passphrase with `ssh-keygen -p` (wk cannot use
  passphrase-protected keys)

### Login (Cursor Cloud Agents)

On Cloud Agent VMs, unset a stale profile token, pass the live `gh` token
explicitly, then load the profile:

```sh
# Cloud Agent VM only — refuse to mutate a developer machine.
[ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
[ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor' — stop and ask" >&2; exit 1; }

unset HOMEBREW_GITHUB_API_TOKEN 2>/dev/null || true
mkdir -p ~/.docker
wk login --github "$(gh auth token)" || { echo "wk login failed" >&2; exit 1; }
source ~/.wk/profile
```

This mints short-lived tokens (~24h) for Artifactory, Docker, Drydock, and
Dart Pub. `mkdir -p ~/.docker` first: `wk login` merges Drydock creds into
`~/.docker/config.json` and skips that merge if the directory is missing.
Use the same command for initial auth and mid-session refresh.

**Do not use bare `wk login` on Cloud Agents.** Prefer the explicit
`--github "$(gh auth token)"` form so login always uses the live installation
token. Older `wk` builds could prefer a stale `HOMEBREW_GITHUB_API_TOKEN` from
`~/.wk/profile` and exit 0 without minting Artifactory / Pub / Docker
credentials. Desktop / local engineer login flows are out of scope here.

**Why explicit `--github` stays canonical:** [wk#1853](https://github.com/Workiva/wk/pull/1853)
makes current `wk` prefer `gh auth token` when `HOSTNAME=cursor`, so bare
`wk login` often works on a fresh VM with a current `wk` build. We still teach
the explicit flag because: (1) Cloud Agent snapshots may carry an older `wk`
binary; (2) `source ~/.wk/profile` succeeding does not prove the latest login
minted new credentials — a 24h-old profile masks a bare login that exited 0
without refreshing Artifactory/Pub/Docker tokens.

**Validation pitfall — stale profile masking:** a green
`source ~/.wk/profile && make dev-deps` (or similar) does **not** prove the
latest `wk login` succeeded. An older token in `~/.wk/profile` can keep
installs working for ~24h after a failed or bare login. Prefer the gh-backed
refresh every boot, and treat registry 401/403s as auth problems first.

### Registry 401s mean wk login

A 401/403 from `workivaeast.jfrog.io`, `pub.workiva.org`, or Drydock means
this shell has no `wk` credentials. Install `wk` if it is missing, run the
gh-backed login above, and run the same install command again in a shell
that has sourced `~/.wk/profile`.

Do **not**, even when it would make install pass:

- Rewrite lockfile `resolved` URLs, `.npmrc`, pip or uv indexes, or
  `pubspec.lock` hosts to a public registry (npmjs, PyPI, pub.dev). That
  holds even when the integrity hash matches the public tarball, and even
  when the script restores the file afterward. The lockfile pins Artifactory
  on purpose.
- Delete the lockfile, or swap `npm ci` for `npm install` to re-resolve.
- Ask the user for `NODE_AUTH_TOKEN`, a JFrog token, or any registry secret.
  Workiva registries never need a hand-supplied secret on a Cloud Agent;
  `wk login --github "$(gh auth token)"` mints them. This overrides the
  builtin skill's "request the secret" step for these hosts.

If the gh-backed login fails, or the fetch still returns 401/403 after one
fresh login, stop. Report the failing host and the `wk doctor` output. Do
not snapshot, build, or propose a Save.

### During setup (one-time, cached in snapshot)

1. Install wk using the commands above.
2. Run `mkdir -p ~/.docker; wk login --github "$(gh auth token)" || { echo "wk login failed" >&2; exit 1; }; source ~/.wk/profile` to
   verify auth works.
3. The wk binary, PATH config, and the rc line that sources `~/.wk/profile`
   persist in the snapshot.

### `install` vs `start`

`.cursor/environment.json` has two lifecycle fields. Do not collapse them.

| Field | When it runs | What belongs there |
|-------|----------------|--------------------|
| `install` | Environment **build**, and snapshot miss / repair | Heavy, idempotent setup. The build must be green. |
| `start` | **Every** session boot from a saved build | Processes and short-lived credentials. Binaries and PATH survive the snapshot; dockerd and `wk` tokens do not. Warm boots **skip** `install`. |

Auth refresh belongs in **both**: `install` so the build can fetch, `start`
so warm boots are authenticated. If the repo has no `start`, add one rather
than assuming `install` re-runs every session.

Both scripts run in their own process. Their `export`s and
`source ~/.wk/profile` do not reach agent shells; the rc lines from
[Install](#install) do.

dockerd is never baked as a running process. Start or adopt it in `start`
(and in `install` when the **build itself** needs Hub codegen).

### Toolchain installs

- **Never pipe a remote script into a shell** (`curl … | bash`,
  `wget -O- … | sh`). Download it to a file, then run the file. For
  installers from outside Workiva (nvm, protoc, pnpm), pin the version in the
  URL and check a sha256 before running:

  ```sh
  NVM_VERSION=v0.40.3
  NVM_INSTALL_SHA256=2d8359a64a3cb07c02389ad88ceecd43f2fa469c06104f92f98df5b6f315275f
  curl -fsSL "https://raw.githubusercontent.com/nvm-sh/nvm/${NVM_VERSION}/install.sh" -o /tmp/nvm-install.sh
  echo "${NVM_INSTALL_SHA256}  /tmp/nvm-install.sh" | sha256sum --check -
  bash /tmp/nvm-install.sh
  rm -f /tmp/nvm-install.sh
  ```

  For `wk`, use the [Install](#install) bootstrap. It checks the release
  binary's build provenance with `gh attestation verify` instead of a pinned
  checksum.
- **Read versions from the repo** (`.tool-versions`, `engines`,
  `packageManager`) instead of hardcoding them in the script.
- **Node:** use the image's Node when it satisfies `engines.node`, with
  `corepack enable` for the repo's `packageManager`. Otherwise install the
  version the repo pins and put its `bin` ahead of the image's Node on PATH,
  in the script and in the rc line. The image's Node (22 today) is already on
  PATH, so a newer Node that is installed but not first is not the one agents
  get.

### Update script (when creating missing config)

When wk is needed and there is **no** committed install/start yet, put
gh-backed login in both fields:

```sh
# Cloud Agent VM only — refuse to mutate a developer machine.
[ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
[ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor' — stop and ask" >&2; exit 1; }

unset HOMEBREW_GITHUB_API_TOKEN 2>/dev/null || true
mkdir -p ~/.docker
wk login --github "$(gh auth token)" || { echo "wk login failed" >&2; exit 1; }
source ~/.wk/profile
```

Tokens last ~24 hours but must be refreshed on every boot (each environment
session starts without them). Place this before any dependency install or
build commands that need Artifactory, Docker, Drydock, or Dart Pub access. If
auth fails mid-session because tokens expired, re-run the same gh-backed
command.

Example update scripts:

```sh
# Go-only (GitHub private modules) — no wk needed if this succeeds
go mod download
```

```sh
# Go + Artifactory/Docker/Drydock — gh-backed login before fetch
unset HOMEBREW_GITHUB_API_TOKEN 2>/dev/null || true
mkdir -p ~/.docker
wk login --github "$(gh auth token)" || { echo "wk login failed" >&2; exit 1; }
source ~/.wk/profile
go mod download
```

```sh
# Python / uv with a JFrog-pinned index
unset HOMEBREW_GITHUB_API_TOKEN 2>/dev/null || true
mkdir -p ~/.docker
wk login --github "$(gh auth token)" || { echo "wk login failed" >&2; exit 1; }
source ~/.wk/profile
# UV_INDEX_URL / UV_DEFAULT_INDEX come from ~/.wk/profile
make dev-deps
```

## Private dependencies

Private GitHub repo dependencies must be declared in
`.cursor/environment.json` **before** a setup agent can fetch them. If you
are adding entries for the first time, read "Two-phase setup when adding
repositoryDependencies" — this session will not have access until a second
agent runs.

Go repos that depend on private `github.com/Workiva/*` modules must declare
them in `.cursor/environment.json` so the agent's GitHub token is scoped to
include those repos:

```json
{
  "repositoryDependencies": ["github.com/Workiva/go-errcontext"]
}
```

How to find them (**hybrid** — script baseline, agent amends):

1. Read `references/repository-dependencies.md` in this skill folder, then
   scan every `go.mod` and `**/parsimony.yml` (skip `vendor/`), plus
   Makefiles/update scripts when Parsimony may be installed from GitHub. Use
   the resulting `repositoryDependencies` as the **baseline** (go.mod
   require/replace with `/vN` stripped, every distinct Parsimony `git.repo`,
   and `github.com/Workiva/parsimony` when that tool is cloned/installed from
   GitHub — not only via wk plugin).
2. Follow coverage / unknowns / agentGuidance in that reference. **Add**
   private GitHub slugs the script does not cover when evidence warrants.
   **Do not drop** a scripted suggestion without an explicit reason (e.g.
   optional/docs-only path this env will not fetch).
3. Prefer that reference over hand-scanning go.mod/Parsimony; hand work is
   for amend and verification, not a second discovery path.

Node `@workiva/*` packages come from Artifactory (authenticated via the
gh-backed `wk login` in Authentication above), not from GitHub. They do NOT
need `repositoryDependencies`.

**Agent amend (not yet scripted):**

- Python: `git+https://github.com/Workiva/*` in `pyproject.toml` or
  `requirements*.txt`
- Dart: `git:` dependencies pointing to `github.com/Workiva/*` in
  `pubspec.yaml`. Private Dart packages from Workiva's pub registry require
  the gh-backed `wk login` (Dart Pub), not `repositoryDependencies`
- Submodules / unusual vendoring that still need Cloud Agent token scope

## Two-phase setup when adding repositoryDependencies

When a repo depends on other private GitHub repos, those repos must be listed
in `.cursor/environment.json` under `repositoryDependencies`. **The GitHub
token on the current agent session is scoped only to the primary repo plus
dependencies that were already applied when this session started.** Adding
new `repositoryDependencies` entries during this session does **not** grant
access to those repos until a **new** environment setup agent runs with the
updated config.

A **new unlinked** environment-setup session can 404 on a slug that is
**already committed**. Treat `git clone` / parsimony / `go mod` 401/404
"Repository not found" on a listed `github.com/Workiva/*` dep as this
handoff — not as a missing slug and not as a reason to rewrite scripts.

This is expected — not a failure to fix with workarounds. The first agent
cannot install or verify fetches from newly-added dependency repos.

### First agent — do as much as you can, then hand off

1. Discover all private repo dependencies (see above).
2. Create or update `.cursor/environment.json` with the complete
   `repositoryDependencies` list, update script, and install commands.
3. Install and configure everything that does **not** require fetching from
   dependency repos not yet on your token (e.g. wk CLI, PATH, update script
   structure, non-GitHub package registries).
4. Persist with a **PR and a Save** ([Commit load-bearing setup](#commit-load-bearing-setup)).
5. Tell the user setup is **partially complete**. They must **Save the
   build and merge the PR**, then run a second environment setup agent.
   Deliver this in regular chat — do **not** wrap it in `<external_action>`.
   Using `<external_action>` here blocks Save. Example:

   > I've opened a PR with `.cursor/environment.json` (repositoryDependencies
   > and update script) and proposed the tested build. **Save the build in
   > the Environment panel and merge the PR.** One without the other is not
   > enough. Then launch another environment setup agent so private GitHub
   > deps can install with the updated token scope.
   > Docs: https://wiki.atl.workiva.net/spaces/PTAI/pages/530843165/02.+Cloud+Agent+Environments
   > Issues: `#support-ai-enablement`

Do **not** claim the environment is fully working if dependency install
failed because a private repo was missing from your token scope.

### First agent — do NOT use workarounds

If `go mod download`, `git clone`, or similar fails with 401/403/404 for a
private `github.com/Workiva/*` repo that is not yet in `repositoryDependencies`,
add it to the config and follow the handoff above. **Stop** — do not:

- Search the VM, repo, or secrets for other credentials or tokens with
  broader GitHub access
- Write temporary, stub, or fake files to simulate missing modules or packages
- Vendor or copy dependency source by hand without cloning from GitHub
- Remove or skip private dependencies so install appears to succeed
- Keep retrying the same failing fetch hoping permissions will appear

### Second agent — finish setup

After `repositoryDependencies` is saved and a new setup agent runs, the VM
GitHub token includes those repos. That agent should:

1. Run the update script and dependency install commands.
2. Build and run the project to verify the environment works.
3. Let Cursor manage the snapshot. Do not write it into git.

## environment.json rules

- Use `repositoryDependencies` (a string array of `"github.com/Org/repo"`
  slugs). Do NOT use `repos` with `{ "url": "..." }` objects.
- Do **not** add snapshot ids or snapshot fields. Cursor creates and
  manages snapshots outside git. If a committed file has one, strip it.
- `ports` is an array of objects, not numbers. This is Cursor's schema,
  not a Workiva field, and setup agents keep getting it wrong:

  ```json
  "ports": [{ "name": "web", "port": 8080 }]
  ```

  Never `"ports": [8080]`. `port` is required, `name` is optional.
- Check the file against Cursor's live schema,
  <https://cursor.com/schemas/environment.schema.json>, before you commit
  it. A green snapshot build does **not** mean the JSON is valid; the build
  does not validate `ports`.

## Stack detection hints

| File                                 | Stack        | Typical install                        |
| ------------------------------------ | ------------ | -------------------------------------- |
| `go.mod`                             | Go           | `go mod download`                      |
| `package.json` + `pnpm-lock.yaml`    | Node (pnpm)  | `pnpm install`                         |
| `package.json` + `package-lock.json` | Node (npm)   | `npm ci`                               |
| `package.json` + `yarn.lock`         | Node (yarn)  | `yarn install`                         |
| `pyproject.toml`                     | Python       | `pip install -e '.[dev]'` or `uv sync` |
| `requirements.txt`                   | Python       | `pip install -r requirements.txt`      |
| `pubspec.yaml`                       | Dart/Flutter | `dart pub get`                         |
| `build.gradle` / `build.gradle.kts`  | JVM (Gradle/Kotlin) | `./gradlew build` or repo Makefile |
| `Cargo.toml`                         | Rust         | `cargo build`                          |
| `Makefile`                           | Any          | Check for install/setup targets        |

If a `Makefile` exists, prefer its install/setup target over the raw package
manager command — it often wraps additional setup steps.

## Docker jobs (not “has `.wk-local/` → always up”)

`.wk-local/` directory presence is **neither necessary nor sufficient**
for `wk local up`. **List the directory** before concluding it is absent or
unused. Classify **every** applicable job — a checkout can be codegen
**and** a producer fragment. Producer never implies `up`; codegen never
implies `up`; only a consumer signal does.

**Decisive test for consumer:** do this checkout's README, docs, or
Makefile tell developers to run **this app against** a wk-local stack? Any
spelling counts:

- `wk local up …` or `wk-local up …`
- `./launch_local.sh -profile=…` (or `-setup_file=…`) from a wk-local
  checkout
- a local-backend guide that opens the app with `?mockAuth=true`

Frontends and microfrontends are the common case. Some have **no**
`.wk-local/` (Magellan); others have one that only lists profiles and
features (doc_plat_client). Either way, the services they call, such as
skaardb / Cerberus, come from wk-local. Supporting signals, not decisive
alone: a ConnectRPC or REST
client for a Workiva backend service, a `mockAuth` query param in app or
functional-test code. If nothing in the checkout runs the app against
wk-local, it is not a consumer. If consumer status is ambiguous, do **not**
`wk local up`; say so in the handoff.

`launch_local.sh` alone does not decide. Read what the docs use it for.
Running this app against the stack is a consumer. Packing this service into
wk-local (`make wk-local-backend WK_LOCAL_DIR=…`, compose `depends_on`
services not defined here) is a producer.

On Cloud Agents, translate laptop commands to the `wk local` plugin:
`launch_local.sh -profile=X` or `wk-local up -p=X -f=Y` becomes
`wk local up --no-resource-limits -p=X -f=Y`. Setup files and console
commands (`-setup_file=`, `setversion`, `addprofile`, `openurl`) come from
the legacy wk-local console; check `wk local --help` before assuming the
plugin has them. Use the profile the repo documents. Never invent one.

| Job | Needs dockerd? | Needs `wk local up`? | Signals |
|-----|----------------|----------------------|---------|
| **Codegen / Hub one-shot** | Yes, during `install` | **No** | Repo `.cursor/docker-up.sh` (or equivalent); a codegen script or Makefile `docker run` of a public image during `install` |
| **Consumer stack** | Yes, when the task needs backend | **Yes**, on demand, with the repo-documented profile | This checkout's docs/`Makefile` run the app against wk-local (`wk local`, `wk-local`, or `launch_local.sh -profile=`); often a `?mockAuth=true` URL. No `.wk-local/` needed |
| **Producer fragment** | Only if packing this service into wk-local elsewhere | **No** from this checkout | Compose `depends_on` services **not defined in this file**; Makefile packs this service into a sibling `WK_LOCAL_DIR` rather than running the app against the stack |

Mocked or stubbed frontend tests prove the build and unit suites without
bringing a stack up. Do not `up` when the task only needs those. For a
consumer, the end-to-end proof is the app served locally against the stack
with `?mockAuth=true` (or the repo's documented equivalent).

Record the repo-specific bring-up (profile, features, mockAuth URL) in the
repo's own Cloud Agent doc next to `install` / `start`, the way
doc_plat_client `cloud_agents.md` does. That is repo HOW, not this policy.

Three layers (do not collapse them):

1. **Bake capability** in `install` if the repo needs Docker at all (binary +
   DinD host config: `fuse-overlayfs`, `iptables-legacy`,
   `"containerd-snapshotter": false`, prefer Docker 28.x). Install the
   `local` plugin only for a **consumer**.
2. **Start dockerd** only when this session needs it: Hub codegen during
   `install`, or on demand for a consumer stack. Prefer the repo Docker
   helper. Never start a second daemon alongside a healthy one.
3. **`wk local up --no-resource-limits`** only for consumer bring-up, on
   demand. Never on every boot. Never for producer or codegen-only.

Copy the *split* (packages in `install`, daemon via `start` / `install` when
the build needs it, stack on demand). Do **not** copy “never start dockerd”
into a repo whose `install` must run a Hub image.

- For **any** Docker job (including codegen **without** `.wk-local/`), read
  `cloud-agent-docker`. Prefer repo `.cursor/docker-up.sh`. That skill does
  **not** require `.wk-local/`.
- For consumer `wk local up` only, read `cloud-agent-wk-local` after this
  classification, including consumers with no `.wk-local/`. Skip it for
  producer fragments and codegen-only.
- Repos with no consumer signal, no `.wk-local/`, and no Hub codegen: skip
  DinD.

Docker / `wk local up` is **not** blocked by missing `repositoryDependencies`
token scope. Profile (`-p`) and feature (`-f`) stay with the repo docs.

## Dart Pub and Enable/Save

Private Dart packages need the gh-backed `wk login` above (Pub), not
`repositoryDependencies`.

If `dart pub get` fails with `Invalid token` / `401` for `pub.workiva.org`:

1. Remint **once**: `mkdir -p ~/.docker; wk login --github "$(gh auth token)" || { echo "wk login failed" >&2; exit 1; }; source ~/.wk/profile`
2. Re-run `dart pub get` in a login shell.
3. Do **not** edit, delete, copy, normalize, or symlink Pub token JSON. Do
   **not** add repo Python that rewrites `pub-tokens.json`. Do **not** gate
   install on `curl` Bearer to `/api/packages/…` (not Dart 2.19's lookup).
   Token URL/symlink bugs belong in `wk login`, not `setup.sh`.
4. After running the committed install, grep the log for `WARN:`. Treat a
   `dart pub get` WARN as failed Pub even if the script continued.
5. After one remint, a repeated Pub failure is terminal for this Build.
   **Do not Enable/Save** a Cloud Agent Build whose `dart pub get` **WARN**'d
   or failed. A WARN'd install is not a green baseline — later warm boots
   skip `install` and keep the broken Pub state. Report the Dart auth
   failure instead.

`dart pub get || echo WARN` in a repo script is a skip-if-unauthenticated
guard, not success. Treat WARN as do-not-Save.

## Verification

- **Second agent (or first agent when private-GitHub steps already have
  token scope):** Run the application(s) and demonstrate that the
  environment is working. Follow the **repo Makefile / README** — mocked
  tests or a documented auth-mock flag can prove a frontend without a
  consumer stack. If this is a **consumer** wk-local repo and you brought
  up the stack, confirm it is up as part of that proof. Do **not** treat
  `wk local up` as proof on a producer fragment or codegen-only repo. Do
  not invent health checks. Do not Enable/Save if Dart `pub get` WARN'd
  or if install WARNs left codegen/artifacts the documented proof needs
  missing. Finish with a **PR and tell the user to Save the build and
  merge** ([setup](#commit-load-bearing-setup)).
- **First agent on a new unlinked env, or first agent that added new
  `repositoryDependencies`:** Do not expect private-GitHub fetches (or
  codegen that clones those repos) to succeed. Complete the two-phase
  handoff. Do not workaround. You may still prove mocked/frontend paths
  that do not need those clones.
