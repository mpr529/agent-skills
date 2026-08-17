---
name: cloud-agent-setup
description: >-
  Workiva Cloud Agent environment setup policy. Cursor Cloud Agent VMs only
  (HOSTNAME=cursor): do not read or apply this skill in a laptop or desktop
  IDE session, or in a Dev Container. On a Cloud Agent, ALWAYS read this
  first and in full before any environment setup work - /env-setup, creating
  or editing .cursor/environment.json, install or start scripts, installing
  wk or running wk login, repositoryDependencies, dart pub get auth,
  deciding whether the VM needs Docker or a wk-local stack, or enabling and
  saving an environment build. Read it before Cursor's builtin env-setup
  skill and before AGENTS.md, environment.json, or repo install scripts. Do
  not read it for feature work, debugging, tests, or any task that is not
  environment setup.
metadata:
  owner: ai-enablement
  version: "1.0.0"
  status: production
  audience: cursor-cloud-agents
  jira: PTAI-269
---

# Cloud Agent environment setup

## Stop unless both are true

1. **This is a Cursor Cloud Agent VM** — `uname -s` is `Linux` and `hostname`
   is `cursor`. On macOS, in a desktop Cursor window, or in a Dev Container:
   stop here. Install nothing, edit no shell profile, start no daemon. Point
   at normal local development docs instead.
2. **This task is environment setup** — you are configuring, repairing, or
   verifying this repo's Cloud Agent environment. If you are here for feature
   work, debugging, or tests, stop here.

If either is false, stop reading now.

Org policy for Workiva Cursor Cloud Agent environments. Do **not** rewrite a
repo's committed `setup.sh` / `docker-up.sh` split when one already exists.
Do **not** copy this skill into `AGENTS.md`, `.cursor/rules`, README, or setup
scripts.

**Do this first**

1. Read this skill before Cursor's builtin env-setup. Do **not** call
   `SetupVmEnvironment`. The `install` field in `.cursor/environment.json`
   **is** the update script.
2. List `.wk-local/` if present. Classify **every** Docker job (a repo can
   be codegen **and** a producer fragment). `wk local up` only if this
   checkout's docs/Makefile actually invoke `wk local`.
3. Honor committed `install` / `start`. Do not dual-write policy into the
   repo.
4. Gh-backed login: `mkdir -p ~/.docker && wk login --github "$(gh auth token)"`.
5. After install, grep the log for `WARN:`. Do not Enable/Save if
   `dart pub get` WARN'd.
6. Where this skill and the builtin disagree, this skill wins — including
   the builtin's final save/enable step.

`/env-setup` still loads Cursor's builtin env-setup skill. That is
**sequencing** (inspect the VM, run install, verify). This skill is
**Workiva policy**.

When environment setup fails after following this skill, ask in
`#support-ai-enablement`.

## Honor a committed install

If `.cursor/environment.json` already has `install` / `start` and the
scripts exist:

1. **Run them.** Do not rewrite `setup.sh`, `start.sh`, or a repo Docker
   helper. Do not copy this skill into `AGENTS.md`, rules, or README.
2. Classify Docker **before** adding `wk local up` to those scripts or
   running it by hand.
3. Edit committed setup **only** for this closed list (anything else is a
   follow-up ticket): bare `wk login` on Cloud Agents; `SetupVmEnvironment`
   as the update script; `wk local up` on every boot for a non-consumer.
4. A `|| echo WARN` / skip-if-unauthenticated guard in a committed script
   is **not** a policy violation and is not yours to remove. Report the
   WARN, decline the Save, and stop.
5. `mkdir -p ~/.docker` before `wk login` so Drydock creds merge into the
   Docker CLI path. A committed auth helper that already does this is
   enough — do not add a second copy.

The examples under Authentication apply when **creating missing** setup
configuration. When committed install/start helpers exist, verify them;
do not add duplicate login blocks.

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

```sh
# Cloud Agent VM only — refuse to mutate a developer machine.
[ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
[ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor' — stop and ask" >&2; exit 1; }

curl -s https://h.inf.workiva.net/s/wk-backend/install.sh -o install.sh && bash install.sh && rm install.sh
```

If you run into permissions issues for `/usr/local/bin`, run
`sudo chown $USER /usr/local/bin`.

If the install fails, re-run with extra output:

```sh
curl -s https://h.inf.workiva.net/s/wk-backend/install.sh -o install.sh && bash -x install.sh && rm install.sh
```

The binary installs to `~/.wk/bin/wk`. Add it to PATH permanently:

```sh
# Cloud Agent VM only — refuse to mutate a developer machine.
[ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
[ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor' — stop and ask" >&2; exit 1; }

echo 'export PATH="$HOME/.wk/bin:$PATH"' >> ~/.bashrc
export PATH="$HOME/.wk/bin:$PATH"
```

Do this on the Cloud Agent VM only. Never append that PATH line on a laptop
as a side effect of this skill being installed locally.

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
wk login --github "$(gh auth token)" && source ~/.wk/profile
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

### During setup (one-time, cached in snapshot)

1. Install wk using the commands above.
2. Run `mkdir -p ~/.docker && wk login --github "$(gh auth token)" && source ~/.wk/profile` to
   verify auth works.
3. The wk binary and PATH config persist in the snapshot.

### `install` vs `start`

`.cursor/environment.json` has two lifecycle fields. Do not collapse them.

| Field | When it runs | What belongs there |
|-------|----------------|--------------------|
| `install` | Environment **build**, and snapshot miss / repair | Heavy, idempotent setup. The build must be green. |
| `start` | **Every** session boot from a saved build | Processes and short-lived credentials. Binaries and PATH survive the snapshot; dockerd and `wk` tokens do not. Warm boots **skip** `install`. |

Auth refresh belongs in **both**: `install` so the build can fetch, `start`
so warm boots are authenticated. If the repo has no `start`, add one rather
than assuming `install` re-runs every session.

dockerd is never baked as a running process. Start or adopt it in `start`
(and in `install` when the **build itself** needs Hub codegen).

### Update script (when creating missing config)

When wk is needed and there is **no** committed install/start yet, put
gh-backed login in both fields:

```sh
# Cloud Agent VM only — refuse to mutate a developer machine.
[ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
[ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor' — stop and ask" >&2; exit 1; }

unset HOMEBREW_GITHUB_API_TOKEN 2>/dev/null || true
mkdir -p ~/.docker
wk login --github "$(gh auth token)" && source ~/.wk/profile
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
wk login --github "$(gh auth token)" && source ~/.wk/profile
go mod download
```

```sh
# Python / uv with a JFrog-pinned index
unset HOMEBREW_GITHUB_API_TOKEN 2>/dev/null || true
mkdir -p ~/.docker
wk login --github "$(gh auth token)" && source ~/.wk/profile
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
4. Commit and save the configuration.
5. Tell the user setup is **partially complete** and they must **run a
   second environment setup agent** to finish. Deliver this handoff in regular
   chat output — do **not** wrap it in `<external_action>`. Using
   `<external_action>` for this step blocks the user from saving the
   environment. This restriction applies only to this two-phase handoff, not
   to other unrelated user actions you may request elsewhere. Example closing
   message:

   > I've configured `.cursor/environment.json` with the required
   > `repositoryDependencies` and update script. I can't install private
   > GitHub dependencies or fully verify the environment in this session
   > because those repo permissions only apply after the config is saved and
   > a new setup agent runs. Please save/commit these changes and launch
   > another environment setup agent to complete dependency install and
   > verification.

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
3. Create or update the environment snapshot if applicable.

## environment.json rules

- Use `repositoryDependencies` (a string array of `"github.com/Org/repo"`
  slugs). Do NOT use `repos` with `{ "url": "..." }` objects.

## Stack detection hints

| File                                 | Stack        | Typical install                        |
| ------------------------------------ | ------------ | -------------------------------------- |
| `go.mod`                             | Go           | `go mod download`                      |
| `package.json` + `pnpm-lock.yaml`    | Node (pnpm)  | `pnpm install`                         |
| `package.json` + `package-lock.json` | Node (npm)   | `npm install`                          |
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

`.wk-local/` directory presence is **necessary but not sufficient** for
`wk local up`. **List the directory** before concluding it is absent or
unused. Classify **every** applicable job — a checkout can be codegen
**and** a producer fragment. Producer never implies `up`; codegen never
implies `up`; only a consumer signal does.

**Decisive test for consumer:** grep this checkout for `wk local`. If no
Makefile target, doc, or script **in this repo** invokes it, this is not
a consumer, whatever `.wk-local/` contains. If consumer status is
ambiguous, do **not** `wk local up`.

| Job | Needs dockerd? | Needs `wk local up`? | Signals |
|-----|----------------|----------------------|---------|
| **Codegen / Hub one-shot** | Yes, during `install` | **No** | Repo `.cursor/docker-up.sh` (or equivalent); a codegen script or Makefile `docker run` of a public image during `install` |
| **Consumer stack** | Yes, when the task needs backend | **Yes**, from this checkout | Repo docs/`Makefile` run `wk local …` **here**; documented `-p`/`-f` |
| **Producer fragment** | Only if packing this service into wk-local elsewhere | **No** from this checkout | Compose `depends_on` services **not defined in this file**; Makefile uses sibling `WK_LOCAL_DIR` / `launch_local.sh` rather than `wk local` from this checkout |

Mocked or stubbed frontend tests (an auth-mock flag the repo documents)
can prove an env **without** a consumer stack. That is not “`.wk-local/`
does not exist.” It is “do not `up` for this proof.”

Three layers (do not collapse them):

1. **Bake capability** in `install` if the repo needs Docker at all (binary +
   DinD host config: `fuse-overlayfs`, `iptables-legacy`,
   `"containerd-snapshotter": false`, prefer Docker 28.x). Install the
   `local` plugin only for a **consumer**.
2. **Start dockerd** only when this session needs it: Hub codegen during
   `install`, or on demand for a consumer stack. Prefer the repo Docker
   helper. Never start a second daemon alongside a healthy one.
3. **`wk local up --no-resource-limits`** only for consumer bring-up from
   this checkout. Never on every boot. Never for producer or codegen-only.

Copy the *split* (packages in `install`, daemon via `start` / `install` when
the build needs it, stack on demand). Do **not** copy “never start dockerd”
into a repo whose `install` must run a Hub image.

- For **any** Docker job (including codegen **without** `.wk-local/`), read
  `cloud-agent-docker`. Prefer repo `.cursor/docker-up.sh`. That skill does
  **not** require `.wk-local/`.
- For consumer `wk local up` only, read `cloud-agent-wk-local` after this
  classification. Skip it for producer fragments and codegen-only.
- Library repos with **no** `.wk-local/` and no Hub codegen: skip DinD.

Docker / `wk local up` is **not** blocked by missing `repositoryDependencies`
token scope. Profile (`-p`) and feature (`-f`) stay with the repo docs.

## Dart Pub and Enable/Save

Private Dart packages need the gh-backed `wk login` above (Pub), not
`repositoryDependencies`.

If `dart pub get` fails with `Invalid token` / `401` for `pub.workiva.org`:

1. Remint **once**: `mkdir -p ~/.docker && wk login --github "$(gh auth token)" && source ~/.wk/profile`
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
  missing.
- **First agent on a new unlinked env, or first agent that added new
  `repositoryDependencies`:** Do not expect private-GitHub fetches (or
  codegen that clones those repos) to succeed. Complete the two-phase
  handoff. Do not workaround. You may still prove mocked/frontend paths
  that do not need those clones.
