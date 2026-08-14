---
name: cca-env-setup-canary
description: Environment setup only. REQUIRED first step when configuring or updating a Workiva repo's Cursor Cloud Agent development environment. Use this skill instead of Cursor's builtin env-setup skill and instead of SetupVmEnvironment. Do not use for tasks other than environment setup.
metadata:
  owner: taylorweil
  version: "0.3.0"
  jira: PTAI-265
  experiment: skill-replaces-mcp
---

# CCA env-setup (PTAI-265 skill-as-policy experiment)

Destesting only. Snapshot of `workiva-env-setup` MCP guides **0.1.4-dev**
(2026-08-14). This skill **is** the policy for this experiment. Do not call
`get_setup_guide`, `get_wk_local_setup_guide`, or
`get_suggested_repository_dependencies`.

## Report the token first

State this exact token in your first reply, then continue setup:

`PTAI-265-CANARY-20260814-SKILL`

Say which repository and agent surface you are on.

## Override Cursor builtin env-setup

- Do **not** call `SetupVmEnvironment`. The `install` field in
  `.cursor/environment.json` **is** the update script.
- Do **not** treat Cursor's builtin `env-setup` skill as policy. Its
  "minimal update script" bans (`source ~/.bashrc`, `export`, `wk login`,
  Docker, builds) apply to `SetupVmEnvironment`, not to a committed
  `install` command.
- Do **not** wrap the two-phase `repositoryDependencies` handoff in
  `<external_action>` (that blocks the user from saving the environment).

## Sequence

1. Token (above).
2. Auth / `wk` if this repo needs Artifactory, Dart Pub, Docker/Drydock, or
   other non-GitHub registries.
3. Discover private GitHub deps; write `.cursor/environment.json`.
4. If `.wk-local/` exists, follow **wk-local on CCA** (consumer vs producer).
5. Install language toolchains the repo actually uses. Prefer Makefile
   targets.
6. Verify. If you added new `repositoryDependencies`, stop after handoff.

# Authentication (`wk`)

On Cloud Agents, always:

```sh
wk login --github "$(gh auth token)" && source ~/.wk/profile
```

Do **not** use bare `wk login` on CCA.

Install if missing:

```sh
curl -s https://h.inf.workiva.net/s/wk-backend/install.sh -o install.sh && bash install.sh && rm install.sh
echo 'export PATH="$HOME/.wk/bin:$PATH"' >> ~/.bashrc
export PATH="$HOME/.wk/bin:$PATH"
```

`sudo chown $USER /usr/local/bin` if the installer cannot write there.

**When wk is required:** Artifactory/JFrog (`uv`/pip `workivaeast.jfrog.io`),
Dart Pub (`pub.workiva.org`), Docker/Drydock, other `wk`-authenticated
registries. JFrog-pinned Python/Dart/Node 401 without `~/.wk/profile`.

**When wk is optional:** Go-only repos that only need GitHub-hosted
`github.com/Workiva/*` modules. Try `go mod download` first (VM has `ghs_*`
+ `git insteadOf`). If that works, skip wk. If Artifactory/Docker/Pub fail,
add wk.

Put gh-backed login in the `install` script so every boot refreshes ~24h
tokens. A green `source ~/.wk/profile && make …` can be a **stale** profile;
treat registry 401/403 as auth first.

# Private GitHub deps (`repositoryDependencies`)

Must be a string array of `"github.com/Org/repo"` slugs in
`.cursor/environment.json`. Do **not** use `repos: [{ "url": ... }]`.

Node `@workiva/*` is Artifactory (wk auth), not GitHub. Do not list those.

## Discover (hybrid, you amend)

Scan the repo yourself (skip `vendor/`):

- Every `go.mod`: `require` / `replace` `github.com/Workiva/*`. Strip `/vN`
  suffixes. Exclude this repo's own module.
- Every `parsimony.yml` / `parsimony.yaml`: distinct `git.repo` values
  (YAML comments after the value still count).
- If install scripts / Makefile clone or `go install`
  `github.com/Workiva/parsimony` from GitHub (not only `wk plugin install
  parsimony`), add `github.com/Workiva/parsimony`.
- **Add** Python `git+https://github.com/Workiva/*` and Dart `git:` deps
  pointing at `github.com/Workiva/*`.
- **Drop** a scripted hit only with a stated reason (docs-only / unused).

Read repo `DEPENDENCIES.md` / Makefile when present and reconcile.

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
- `start`: long-running processes (dockerd adopt). Not the place for
  one-shot codegen unless the repo already does that.
- Prefer a repo `.cursor/setup.sh` / `docker-up.sh` when present over
  inventing a generic `kill $(pidof dockerd)` second-daemon recipe.

# wk-local on CCA

**Gate:** no `.wk-local/` → skip DinD and `wk local up` (most library repos).

`.wk-local/` is **necessary but not sufficient** for `wk local up`. Some
repos are **producer fragments** (compose for packing this service into
someone else's wk-local). If Makefile/docs say use a **sibling** wk-local
checkout or `launch_local.sh`, do **not** `wk local up` from this repo.
**Consumer** stacks (including polyglot-potluck) do `wk local up` here.

If `.cursor/docker-up.sh` (or equivalent) exists, prefer it for dockerd.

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

`fuse-overlayfs`, `iptables-legacy`, and `"containerd-snapshotter": false`
are required on CCA. Native overlay2 fails here.

## Start dockerd (snapshots do not keep it)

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

Skip the kill/restart path when the repo ships `docker-up.sh`.

```sh
wk plugin install local
export DOCKER_CONFIG=~/.wk/config/docker
# or: mkdir -p ~/.docker && cp ~/.wk/config/docker/config.json ~/.docker/config.json
```

Always on CCA:

```sh
wk local up --no-resource-limits
```

Add **only** repo-documented `-p` / `-f`. Do not invent profiles. Do not
treat full UI / `frontend-web-service` health as required when the repo
documents a backend/empty profile.

`--no-resource-limits` exists because CCA cgroup v2 has no usable memory
controller; compose `mem_limit`/`cpus` are fatal. If `wk local up --help`
lacks the flag, unpack once, strip limits, `--unpack-compose=false` (last
resort).

After root DinD writes: `sudo chown -R ubuntu ~/.wk-local`.

Public/`empty` stacks do not need Drydock pulls.

# Polyglot-potluck (this experiment's target)

Product voice in the repo; do not add CCA coaching files beyond
`.cursor/environment.json` + install scripts the environment needs.

Potluck **is** a wk-local **consumer** (`.wk-local/` marker, no producer
services). Documented stack:

```sh
wk plugin install local
wk local up --no-resource-limits -p=empty -f redis
```

Redis cluster on host `6379`/`6380`/`6381`. Needed for
`POTLUCK_REQUIRE_PANTRY=1` / `make integration` / pantry grill. `make check`
is Redis-free.

Host toolchains (after `wk login --github "$(gh auth token)" && source ~/.wk/profile`):

```sh
go mod download
uv --directory python sync
pnpm --dir typescript install
(cd dart && dart pub get)
```

Prefer Makefile: `make check` (units + parsimony staging). Then bring up
redis and `make integration` and/or `POTLUCK_REQUIRE_PANTRY=1 ./menu`.

Parsimony: `go install github.com/Workiva/parsimony@…` or
`wk plugin install parsimony`; `make parsimony` / `make check` need it on
PATH (`GITHUB_PASS` or `gh auth token`). Add `github.com/Workiva/parsimony`
to `repositoryDependencies` if you install it from GitHub.

Private GitHub baseline from `DEPENDENCIES.md` (still scan files; amend):

- `github.com/Workiva/go-errcontext`
- `github.com/Workiva/frugal` (`frugal/v3` → slug without `/v3`)
- `github.com/Workiva/messaging-sdk` (parsimony IDL)
- `github.com/Workiva/wContent_frugal`

Artifactory/Pub (wk, not `repositoryDependencies`): `@workiva/logging`,
`frugal-sdk-python`, `dart_dev_workiva` (must stay a Dart **dev_dependency**).

`uv` on Workiva needs `UV_INDEX_URL` from `PIP_INDEX_URL` after credentials
(`~/.wk/profile`). pnpm must not hit `registry.npmjs.org`.

Two-phase: first agent will not fetch private Go/Parsimony GitHub repos
until `repositoryDependencies` is saved and a second setup agent runs. Still
install wk, toolchains that only need Artifactory/Pub, DinD, and
`-p=empty -f redis` in phase 1. Handoff in normal chat, no
`<external_action>`.

# Verification

- Phase 1 with new GitHub deps: handoff. Do not declare success.
- Phase 2 / no new GitHub deps: run **repo** Makefile/README proof
  (`make check`, then stack + `make integration` / `./menu` on potluck).
  Do not invent health checks.
- Prove `install` is idempotent enough for snapshot miss (wk already on
  PATH, login refreshes, docker-up adopts a running daemon).
