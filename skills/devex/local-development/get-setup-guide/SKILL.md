---
name: get-setup-guide
description: Environment setup only. REQUIRED first step when configuring or updating a Workiva repo's Cursor Cloud Agent development environment — do not use for tasks other than environment setup. Read this skill before using AGENTS.md, .cursor/environment.json, install scripts, or other repo-local setup instructions when (and only when) running environment setup — even when committed setup instructions already exist. Contains current Workiva-specific setup requirements and guidance that may not appear in the repo.
metadata:
  owner: taylorweil
  version: "0.3.2"
  jira: PTAI-269
  experiment: skill-replaces-mcp
  mcpTool: get_setup_guide
  mcpSnapshot: "0.1.5+ptai-269"
---

# Workiva env-setup (`get_setup_guide`)

Destesting (PTAI-270 / PTAI-269). Snapshot of `workiva-env-setup` MCP
`get_setup_guide` (0.1.5) plus the three Docker jobs and Dart Save overlay.
Do **not** call `get_setup_guide`, `get_wk_local_setup_guide`, or
`get_suggested_repository_dependencies` — read the matching skills in this
plugin instead. Do **not** rewrite a repo's committed `setup.sh` /
`docker-up.sh` split when one already exists.

State this token in your first reply, then continue:

`PTAI-269-CANARY-20260814-032`

**Channel difference vs MCP:** do **not** call `SetupVmEnvironment`. The
`install` field in `.cursor/environment.json` **is** the update script.
Cursor's builtin env-setup "minimal update script" bans apply to
`SetupVmEnvironment`, not to a committed `install` command.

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
  `workivaeast.jfrog.io` (e.g. this monorepo’s `make dev-deps`)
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
echo 'export PATH="$HOME/.wk/bin:$PATH"' >> ~/.bashrc
export PATH="$HOME/.wk/bin:$PATH"
```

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

On Cloud Agent VMs, always pass the live `gh` token explicitly, then load the profile:

```sh
wk login --github "$(gh auth token)" && source ~/.wk/profile
```

This mints short-lived tokens (~24h) for Artifactory, Docker, Drydock, and
Dart Pub. Use the same command for initial auth and mid-session refresh.

**Do not use bare `wk login` on Cloud Agents.** Prefer the explicit
`--github "$(gh auth token)"` form so login always uses the live installation
token. Older `wk` builds could prefer a stale `HOMEBREW_GITHUB_API_TOKEN` from
`~/.wk/profile` and exit 0 without minting Artifactory / Pub / Docker
credentials (current `wk` prefers `gh auth token` on Cloud Agents, but the
explicit flag remains the canonical recipe). Desktop / local engineer login
flows are out of scope here.

**Validation pitfall — stale profile masking:** a green
`source ~/.wk/profile && make dev-deps` (or similar) does **not** prove the
latest `wk login` succeeded. An older token in `~/.wk/profile` can keep
installs working for ~24h after a failed or bare login. Prefer the gh-backed
refresh every boot, and treat registry 401/403s as auth problems first.

### During setup (one-time, cached in snapshot)

1. Install wk using the commands above.
2. Run `wk login --github "$(gh auth token)" && source ~/.wk/profile` to
   verify auth works.
3. The wk binary and PATH config persist in the snapshot.

### Update script (every boot)

When wk is needed, include this in the repo's `.cursor/environment.json`
update script — the shell commands that run on every environment boot:

```sh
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
wk login --github "$(gh auth token)" && source ~/.wk/profile
go mod download
```

```sh
# Python / uv with JFrog-pinned index (e.g. mcp_tools packages)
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

1. Read the `get-suggested-repository-dependencies` skill, then scan every
   `go.mod` and `**/parsimony.yml` (skip `vendor/`), plus Makefiles/update
   scripts when Parsimony may be installed from GitHub. Use the resulting
   `repositoryDependencies` as the **baseline** (go.mod require/replace with
   `/vN` stripped, every distinct Parsimony `git.repo`, and
   `github.com/Workiva/parsimony` when that tool is cloned/installed from
   GitHub — not only via wk plugin).
2. Read `coverage` / `unknowns` / `agentGuidance` from that skill.
   **Add** private GitHub slugs the script does not cover when evidence
   warrants (below). **Do not drop** a scripted suggestion without an
   explicit reason (e.g. optional/docs-only path this env will not fetch).
3. Prefer that skill over hand-scanning go.mod/Parsimony; hand work is for
   amend and verification, not a second discovery path.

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
dependencies that were already declared when this session started.** Adding
new `repositoryDependencies` entries during this session does **not** grant
access to those repos until a **new** environment setup agent runs with the
updated config.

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
| `Cargo.toml`                         | Rust         | `cargo build`                          |
| `Makefile`                           | Any          | Check for install/setup targets        |

If a `Makefile` exists, prefer its install/setup target over the raw package
manager command — it often wraps additional setup steps.

## Docker jobs (not “has `.wk-local/` → always up”)

`.wk-local/` directory presence is **necessary but not sufficient** for
`wk local up`. Classify the job before installing DinD or bringing up a stack.

| Job | Needs dockerd? | Needs `wk local up`? | Signals |
|-----|----------------|----------------------|---------|
| **Codegen / Hub one-shot** | Yes, during `install` | **No** | `.cursor/docker-up.sh`; `generate.sh` / Makefile pulling a public Hub image (e.g. `openapitools/openapi-generator-cli`) |
| **Consumer stack** | Yes, when the task needs backend | **Yes**, from this checkout | Repo docs/`Makefile` run `wk local …` **here**; documented `-p`/`-f` |
| **Producer fragment** | Only if packing this service into wk-local elsewhere | **No** from this checkout | `.wk-local/docker-compose.yml` is a fragment (undefined `depends_on`, sibling `WK_LOCAL_DIR` / `launch_local.sh`). Example: admin_client iam-service |

- Prefer repo `.cursor/docker-up.sh` (or equivalent) to start/adopt dockerd. The generic `kill $(pidof dockerd)` / second-daemon recipe is **fallback only**.
- Read `get-wk-local-setup-guide` only for **consumer** infra (or heal of a stack this checkout actually brings up). Do **not** open it solely because `.wk-local/` exists.
- Do **not** add `wk local up` to `install` or `start` for codegen or producer repos. Copy DPC's *split* (packages in `install`, daemon via `start` / `install` when the build needs it), not DPC's “never start dockerd.”
- Library repos with **no** `.wk-local/` and no Hub codegen: skip DinD.

Docker / `wk local up` is **not** blocked by missing `repositoryDependencies`
token scope. Profile (`-p`) and feature (`-f`) stay with the repo docs.

## Dart Pub and Enable/Save

Private Dart packages need the gh-backed `wk login` above (Pub), not
`repositoryDependencies`.

If `dart pub get` fails with `Invalid token` / `401` for `pub.workiva.org`:

1. Remint **once**: `wk login --github "$(gh auth token)" && source ~/.wk/profile`
2. Re-run `dart pub get` in a login shell.
3. Do **not** add repo Python that rewrites `pub-tokens.json`. Do **not** gate install on `curl` Bearer to `/api/packages/…` (not Dart 2.19's lookup). Token URL/symlink bugs belong in `wk login`, not `setup.sh`.
4. **Do not Enable/Save** a Cloud Agent Build whose `dart pub get` **WARN**'d or failed. A WARN'd install is not a green baseline — later warm boots skip `install` and keep the broken Pub state. Report the Dart auth failure instead.

`dart pub get || echo WARN` in a repo script is a skip-if-unauthenticated
guard, not success. Treat WARN as do-not-Save.

## Verification

- **Second agent (or first agent when no new `repositoryDependencies` are
  needed):** Run the application(s) and demonstrate that the environment is
  working. If this is a **consumer** wk-local repo and you brought up the
  stack (via `get-wk-local-setup-guide`), confirm it is up as part of that
  proof. Do **not** treat `wk local up` as proof on a producer fragment or
  codegen-only repo. Then follow the **repo Makefile / README** for
  integration or functional tests — do not invent health checks. Do not
  Enable/Save if Dart `pub get` WARN'd.
- **First agent that added new `repositoryDependencies`:** Do not expect
  dependency install or full verification to succeed for private-GitHub steps.
  Complete the handoff described in "Two-phase setup when adding
  repositoryDependencies". You may still read the `get-wk-local-setup-guide` skill and bring
  up a public/`empty` stack in this phase when the repo documents one.
