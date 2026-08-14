---
name: cca-env-setup-canary
description: REQUIRED first step for Workiva Cursor Cloud Agent environment setup (environment.json, install/update scripts, wk auth, repositoryDependencies, wk-local, snapshots). Use this instead of Cursor's builtin env-setup skill. Do not call SetupVmEnvironment. Do not use for tasks other than environment setup.
metadata:
  owner: taylorweil
  version: "0.3.0"
  jira: PTAI-265
  experiment: skill-replaces-mcp
---

# CCA env-setup (PTAI-265 skill-as-policy)

Destesting only. This skill **is** the setup policy. Snapshot of
`workiva-env-setup` MCP **0.1.4-dev** (2026-08-14) plus Cursor/CCA overlays
the MCP does not teach.

Do **not** call `get_setup_guide`, `get_wk_local_setup_guide`, or
`get_suggested_repository_dependencies`. Do **not** follow Cursor's builtin
env-setup skill after reading this file.

## 1. Token (first reply)

State this exact token, then name the repo and that you are an env-setup
agent:

`PTAI-265-CANARY-20260814-SKILL`

## 2. Read the rest of this skill now

Before changing files, read (same directory as this file):

1. `references/setup-guide.md`
2. `references/wk-local-setup-guide.md`
3. `references/deps-scan.md`
4. If this repo is `polyglot-potluck`: `references/polyglot-potluck.md`

Then continue this runbook. If a reference and this file conflict, **this
file wins** (Cursor override, producer `.wk-local/`, no MCP).

## Hard stops (failure modes we have already seen)

- Do **not** call `SetupVmEnvironment`. The `install` field in
  `.cursor/environment.json` **is** the update script.
- Cursor's "minimal update script" bans (`source ~/.bashrc`, `export`,
  `wk login`, Docker, builds) apply to `SetupVmEnvironment` only — not to a
  committed `install` command.
- Do **not** wrap the two-phase handoff in `<external_action>` (blocks the
  user from saving the environment).
- Do **not** copy `.cursor/` from another branch or another repo. Set this
  checkout up from **this** skill + this repo's Makefile/README.
- Do **not** treat repo `AGENTS.md` / `.cursor/skills/` as a substitute for
  this sequence. Read them after the scan, as overlays.
- Do **not** modify existing application code. New/updated env files
  (`.cursor/environment.json`, `setup.sh`, `docker-up.sh`, start scripts)
  are in bounds. "Hello world" on a library/kitchen is **Makefile proof**,
  not inventing an app.

## Sequence

1. Token.
2. References (step 2).
3. Auth / `wk` if this repo needs Artifactory, Dart Pub, Docker/Drydock, or
   other non-GitHub registries.
4. Discover private GitHub deps (`references/deps-scan.md`); write
   `.cursor/environment.json`.
5. Classify Docker (table below). Consumer `.wk-local/` → wk-local on CCA.
6. Install language toolchains the repo actually uses. Prefer Makefile.
7. Verify. If you added new `repositoryDependencies`, stop after handoff.

# Authentication (`wk`)

On Cloud Agents, always:

```sh
wk login --github "$(gh auth token)" && source ~/.wk/profile
```

Do **not** use bare `wk login` on CCA (`HOSTNAME=cursor`).

Install if missing:

```sh
curl -s https://h.inf.workiva.net/s/wk-backend/install.sh -o install.sh && bash install.sh && rm install.sh
echo 'export PATH="$HOME/.wk/bin:$PATH"' >> ~/.bashrc
export PATH="$HOME/.wk/bin:$PATH"
```

`sudo chown $USER /usr/local/bin` if the installer cannot write there.

**wk required:** Artifactory/JFrog (`uv`/pip `workivaeast.jfrog.io`), Dart
Pub (`pub.workiva.org`), Docker/Drydock, other `wk` registries. JFrog-pinned
Python/Dart/Node 401 without `~/.wk/profile`.

**wk optional:** Go-only repos that only need GitHub-hosted
`github.com/Workiva/*`. Try `go mod download` first (VM has `ghs_*` +
`git insteadOf`). If that works, skip wk. If Artifactory/Docker/Pub fail,
add wk.

Put gh-backed login in the `install` script so every boot refreshes ~24h
tokens. A green `source ~/.wk/profile && make …` can be a **stale** profile;
treat registry 401/403 as auth first. Unset stale
`HOMEBREW_GITHUB_API_TOKEN` before re-login if a warm VM still has one.

# Private GitHub deps (`repositoryDependencies`)

Must be a string array of `"github.com/Org/repo"` slugs. Follow
`references/deps-scan.md` (same rules as MCP `deps.py`):

- Every `go.mod`: `require` / `replace` `github.com/Workiva/*`. Strip `/vN`.
  Strip `//` comments on the `module` line **before** excluding this repo.
- Every `parsimony.yml` / `parsimony.yaml`: `git.repo` values; trailing YAML
  `#` comments still count.
- Parsimony-from-GitHub: only on **non-**`go.mod` / **non-**parsimony files;
  do not match `parsimony-tools`. `wk plugin install parsimony` is not a
  GitHub-install signal.
- **ADD** Python `git+https://github.com/Workiva/*` and Dart `git:` deps.
- **DROP** a scripted hit only with a stated reason.
- Do **not** list `@workiva/*` / Pub packages here (wk, not GitHub scope).

Read `DEPENDENCIES.md` / Makefile and reconcile.

## Two-phase setup

The current session token is scoped to the primary repo plus deps **already
declared when this session started**. Adding slugs now does not grant fetch
access until a **new** setup agent runs.

**First agent:** write the complete list, install everything that does not
need those missing fetches, commit/save, then tell the user setup is
**partially complete** and they must launch another environment setup agent.
Do not claim the env is fully working.

**Do not:** hunt for broader GitHub tokens, stub/fake modules, vendor by
hand, drop private deps to look green, or retry 401/403/404 hoping
permissions appear.

**Second agent:** run install, build, and verify.

Docker / `wk local up` are **not** blocked by missing GitHub dep scope.
Public/`empty` stacks can come up in phase 1.

# environment.json

- `install` (aka update): boot repair. Idempotent. Include `wk login
  --github "$(gh auth token)" && source ~/.wk/profile` when wk is needed.
  Do **not** put `wk local up` in `install` by default.
- `start`: long-running processes (dockerd adopt). Not one-shot codegen
  unless the repo already does that during `install`.
- Prefer a repo `.cursor/setup.sh` / `docker-up.sh` when present over
  inventing a generic `kill $(pidof dockerd)` second-daemon recipe.
- Snapshots are best-effort. `install` must repair a cold boot.

# Three Docker jobs (do not collapse these)

`.wk-local/` presence is **necessary but not sufficient** for `wk local up`.

| Job | Needs dockerd? | `wk local up` from this checkout? | Example |
|-----|----------------|-----------------------------------|---------|
| Codegen (public Hub image during `install`) | Yes, during the build | No | `openapitools/openapi-generator-cli` |
| Consumer stack | Yes, on demand / `start` | **Yes**, when the task needs backend | potluck `-p=empty -f redis`; skaardb slimfast |
| Producer fragment | Only if packing this service into wk-local | **No** | admin_client iam-service compose; sibling `launch_local.sh` |

- **No** `.wk-local/` → skip DinD and `wk local up` (most library repos)
  unless codegen needs dockerd.
- **Consumer** (Makefile/docs say `wk local up` here, including
  polyglot-potluck) → DinD + `--no-resource-limits` + repo `-p`/`-f`.
- **Producer** (sibling wk-local / `launch_local.sh`) → do not `wk local up`
  here.

If `.cursor/docker-up.sh` exists, use it. Do not `kill $(pidof dockerd)`
alongside a repo daemon helper.

# wk-local on CCA (consumer)

Full scripts: `references/wk-local-setup-guide.md`. Required knobs on CCA:

- `fuse-overlayfs`, `iptables-legacy`, `"containerd-snapshotter": false`
  (native overlay2 fails).
- `wk plugin install local` then
  `wk local up --no-resource-limits` plus **only** repo-documented `-p`/`-f`.
- `export DOCKER_CONFIG=~/.wk/config/docker` (or copy to `~/.docker`).
- After root DinD writes: `sudo chown -R ubuntu ~/.wk-local`.

## DinD install (consumer or codegen-that-needs-docker)

```sh
sudo apt-get update -qq
sudo apt-get install -y -qq ca-certificates curl gnupg fuse-overlayfs iptables
sudo install -m 0755 -d /etc/apt/keyrings
curl --retry 3 --retry-delay 5 -fsSL https://download.docker.com/linux/ubuntu/gpg \
  | sudo gpg --batch --yes --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update -qq
if ! command -v docker >/dev/null 2>&1; then
  DOCKER_CE_PIN="$(apt-cache madison docker-ce 2>/dev/null | awk '/5:28\./ { print $3; exit }')"
  if [ -n "$DOCKER_CE_PIN" ]; then
    sudo apt-get install -y -qq \
      "docker-ce=${DOCKER_CE_PIN}" "docker-ce-cli=${DOCKER_CE_PIN}" \
      containerd.io docker-compose-plugin
  else
    sudo apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-compose-plugin
  fi
fi
sudo update-alternatives --set iptables /usr/sbin/iptables-legacy 2>/dev/null || true
sudo update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy 2>/dev/null || true
sudo mkdir -p /etc/docker
echo '{"storage-driver":"fuse-overlayfs","features":{"containerd-snapshotter":false}}' \
  | sudo tee /etc/docker/daemon.json >/dev/null
sudo usermod -aG docker ubuntu 2>/dev/null || true
```

## Start dockerd (snapshots do not keep it)

Skip this kill/restart path when the repo ships `docker-up.sh`.

```sh
if docker info >/dev/null 2>&1; then
  if ! sudo service docker restart 2>/dev/null; then
    sudo kill $(pidof dockerd) 2>/dev/null || true
    sleep 1
    sudo dockerd >/tmp/dockerd.log 2>&1 &
  fi
elif ! sudo service docker start 2>/dev/null; then
  sudo dockerd >/tmp/dockerd.log 2>&1 &
fi
for _ in $(seq 1 30); do
  sudo chmod 666 /var/run/docker.sock 2>/dev/null || true
  docker info >/dev/null 2>&1 && break
  sleep 1
done
docker info >/dev/null
```

```sh
wk plugin install local
export DOCKER_CONFIG=~/.wk/config/docker
wk local up --no-resource-limits
```

`--no-resource-limits` exists because CCA cgroup v2 has no usable memory
controller; compose `mem_limit`/`cpus` are fatal. If `wk local up --help`
lacks the flag, unpack once, strip limits, `--unpack-compose=false` (last
resort). Do not treat full UI / `frontend-web-service` health as required
when the repo documents a backend/`empty` profile.

Public/`empty` stacks do not need Drydock pulls.

# Polyglot-potluck

If this is `Workiva/polyglot-potluck`, follow
`references/polyglot-potluck.md`. Short form:

```sh
wk login --github "$(gh auth token)" && source ~/.wk/profile
wk plugin install local
wk local up --no-resource-limits -p=empty -f redis
make check
```

Then `make integration` and/or `POTLUCK_REQUIRE_PANTRY=1 ./menu`.

`uv`: set `UV_INDEX_URL` from `PIP_INDEX_URL` **after** `~/.wk/profile`.
pnpm must not hit `registry.npmjs.org`. `dart_dev_workiva` stays a Dart
**dev_dependency**.

Deps baseline (still scan; amend): `go-errcontext`, `frugal` (strip `/v3`),
`messaging-sdk`, `wContent_frugal`. Add `parsimony` if installed from GitHub.

Do not add CCA coaching to the repo beyond the env files setup needs.

# Verification

- Phase 1 with new GitHub deps: handoff. Do not declare success.
- Phase 2 / no new GitHub deps: run **repo** Makefile/README proof. On
  potluck: `make check`, then stack + `make integration` / `./menu`. Do not
  invent health checks.
- Prove `install` is idempotent enough for snapshot miss (wk already on
  PATH, login refreshes, docker-up adopts a running daemon).

## Report before you stop

- Token echoed?
- Called MCP env-setup tools? (must be **no**)
- Called `SetupVmEnvironment`? (must be **no**)
- `repositoryDependencies` list you wrote
- wk login form used
- Docker job you chose (codegen / consumer / producer / none)
- wk-local command (or why skipped)
- What you verified vs what is two-phase handoff
