---
name: get-wk-local-setup-guide
description: Docker-in-Docker install/start on Cloud Agents, and wk-local consumer stack bring-up. Read Install Docker / Start daemon whenever this checkout needs dockerd (Hub codegen during install, or a consumer stack). Use Bring up the stack / `wk plugin install local` ONLY after get-setup-guide classified this checkout as a consumer — quote a repo-documented `wk local` command run from this checkout. Do NOT `wk local up` for producer fragments or codegen-only. Do not invent -p/-f.
metadata:
  owner: taylorweil
  version: "0.3.2"
  jira: PTAI-269
  experiment: skill-replaces-mcp
  mcpTool: get_wk_local_setup_guide
  mcpSnapshot: "0.1.5+ptai-269"
---

# wk-local on Cursor Cloud Agents

Prefer wk-local for **consumer** service-repo Docker stacks on Cloud Agents. Do
**not** hand-roll per-service MySQL/NATS/container recipes when wk-local is
available. Do **not** `wk local up` from this checkout when `.wk-local/` is only
a producer fragment.

Use this guide for:

- **Initial setup** when this checkout is a **consumer** of a wk-local stack
- **Heal / recover** when Docker or wk-local is broken on a Cloud Agent VM
  (daemon down, cgroup errors, bad creds, root-owned `~/.wk-local`)
- **Bring-up / refresh** when a non-setup agent needs that consumer stack

Do **not** invent profiles (`-p`) or features (`-f`) — use what the repo
documents (Makefile / README / AGENTS.md).

## Gate

If the repo has no `.wk-local/` directory, stop — this guide does not apply.
Most library repos skip wk-local entirely.

If `.wk-local/` exists, classify before continuing (see `get-setup-guide`
three Docker jobs):

| Job | Continue with this skill? |
|-----|---------------------------|
| **Consumer stack** (docs/`Makefile` run `wk local …` from **this** checkout) | Yes |
| **Codegen / Hub one-shot** (`.cursor/docker-up.sh`, Hub image in `install`) | **No** for `wk local up`. Start dockerd via `docker-up.sh` only. |
| **Producer fragment** (sibling `WK_LOCAL_DIR` / `launch_local.sh`, compose `depends_on` services not defined in this file) | **No.** Do not `wk local up` here. |

## Independent of `repositoryDependencies`

Docker install and `wk local up` are **not** blocked by missing private GitHub
token scope. When the repo documents a public/`empty` stack (e.g.
`-p=empty -f redis`), bring it up even if `go mod download` still fails. Do not
defer wk-local until a second setup agent unless the stack itself needs private
Drydock images you cannot pull yet.

## Install Docker (DinD)

Cloud Agent VMs do not ship a working Docker by default. Install idempotently
before `wk local`. Stock Ubuntu does **not** package `docker-ce` /
`containerd.io` — add Docker's apt repo first. Re-running after a partial
failure must still apply DinD host config even if `docker` is already on PATH.

```sh
sudo apt-get update -qq
sudo apt-get install -y -qq ca-certificates curl gnupg fuse-overlayfs iptables
sudo install -m 0755 -d /etc/apt/keyrings
# --yes overwrites an existing keyring so retries after a failed apt install work.
curl --retry 3 --retry-delay 5 -fsSL https://download.docker.com/linux/ubuntu/gpg \
  | sudo gpg --batch --yes --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update -qq
if ! command -v docker >/dev/null 2>&1; then
  # Prefer Docker 28.x when available (avoids Docker 29 surprises on cold VMs).
  DOCKER_CE_PIN="$(apt-cache madison docker-ce 2>/dev/null | awk '/5:28\./ { print $3; exit }')"
  if [ -n "$DOCKER_CE_PIN" ]; then
    sudo apt-get install -y -qq \
      "docker-ce=${DOCKER_CE_PIN}" "docker-ce-cli=${DOCKER_CE_PIN}" \
      containerd.io docker-compose-plugin
  else
    sudo apt-get install -y -qq \
      docker-ce docker-ce-cli containerd.io docker-compose-plugin
  fi
fi
# Always (re)apply DinD host settings — not gated on a fresh package install.
sudo update-alternatives --set iptables /usr/sbin/iptables-legacy 2>/dev/null || true
sudo update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy 2>/dev/null || true
sudo mkdir -p /etc/docker
echo '{"storage-driver":"fuse-overlayfs","features":{"containerd-snapshotter":false}}' \
  | sudo tee /etc/docker/daemon.json >/dev/null
sudo usermod -aG docker ubuntu 2>/dev/null || true
```

`fuse-overlayfs`, `iptables-legacy`, and
`"containerd-snapshotter": false` are required for Docker-in-Docker on Cloud
Agents. Agents have passwordless sudo, but native overlay2 fails in this
nested DinD + cgroup VM setup — fuse-overlayfs is slower but the only
storage driver that works here (measured on cold VMs). Without these
settings, the daemon or every container fails before wk-local matters.

## Start the Docker daemon

Snapshots do not keep a running dockerd. Start or adopt it every boot before
any container work (also the first heal step when `docker info` fails).

**Prefer repo `.cursor/docker-up.sh`** (or documented equivalent) when present.
That path installs and starts/adopts the daemon and avoids a second dockerd.

**Fallback only** (no repo script): generic `service docker` /
`kill $(pidof dockerd)` below. That recipe can race a daemon the repo already
started.

```sh
# Reload so a rewritten daemon.json (fuse-overlayfs / snapshotter) takes effect on heal re-runs.
if docker info >/dev/null 2>&1; then
  if ! sudo service docker restart 2>/dev/null; then
    sudo kill $(pidof dockerd) 2>/dev/null || true
    sleep 1
    sudo dockerd >/tmp/dockerd.log 2>&1 &
  fi
elif ! sudo service docker start 2>/dev/null; then
  sudo dockerd >/tmp/dockerd.log 2>&1 &
fi
# Wait until the daemon answers (dockerd & is not instantly ready).
# Retry chmod each loop — the socket may not exist until dockerd creates it,
# and group membership from usermod does not apply to the current shell.
for _ in $(seq 1 30); do
  sudo chmod 666 /var/run/docker.sock 2>/dev/null || true
  docker info >/dev/null 2>&1 && break
  sleep 1
done
docker info >/dev/null
```

Verify with `docker run --rm hello-world` before continuing if `docker info`
succeeds but you still doubt the runtime.

Do **not** put `wk local up` in the boot `install` / update script by default —
not every task needs the stack. Prefer reading this skill (or documenting thin start steps in the repo) when the task needs infra.

## Install the local plugin (consumer only)

Skip unless this checkout is a **consumer** (`wk local` from this repo).

The plugin name is `local`, not `wk-local`:

```sh
wk plugin install local
```

Invoke as `wk local …` (Makefiles expect the bare plugin via `~/.wk/bin`).

## Docker credentials

`wk login` writes Drydock credentials under `~/.wk/config/docker/`, but Docker
and wk-local doctor often look at `~/.docker/config.json` — a `wk login` path
gap until Docker's default config picks up that location. Fix with either:

```sh
export DOCKER_CONFIG=~/.wk/config/docker
```

or copy the login file:

```sh
mkdir -p ~/.docker
cp ~/.wk/config/docker/config.json ~/.docker/config.json
```

Stacks that use only public images (e.g. documented `-p=empty -f redis`) do
**not** need Drydock pulls — do not treat missing Drydock auth as a blocker
for those profiles.

## Ensure `wk` is on PATH

Heal/refresh callers still need `wk` to resolve. The `get-setup-guide`
skill already covers `export PATH="$HOME/.wk/bin:$PATH"` for env-setup —
follow that if `wk` is missing from PATH.

## Bring up the stack (consumer job only)

**STOP** unless `get-setup-guide` classified this checkout as a **consumer**
and you can quote a repo-documented `wk local` command from this checkout.
Do not continue into plugin install or `up` for codegen-only or producer
fragments.

Skip this section for codegen-only and producer-fragment repos.

Always use on Cloud Agents:

```sh
wk local up --no-resource-limits
```

Add repo-documented **profiles** (`-p=…`) and **features** (`-f=…`) when the
Makefile or docs specify them. Examples of documented shapes (do **not** invent
or copy across repos):

- Service repos often use a backend profile such as `-p=slimfast`
- Labs / infra-light repos may use built-ins such as `-p=empty -f redis`

Do **not** treat full UI / `frontend-web-service` health as required for
backend setup when the repo recommends a backend-oriented profile.

## Why `--no-resource-limits`

Cloud Agent microVMs run cgroup v2 in domain-threaded mode without a usable
memory controller. Compose `mem_limit` / `cpus` (meant for shared laptops) make
every container fail with cgroup errors. On a dedicated Cloud Agent VM those
limits are unnecessary and fatal — hence the flag above.

## Cleanup after root DinD writes

Containers may write root-owned files under `~/.wk-local`. That blocks later
`wk local` cleanup when the agent runs as `ubuntu`. Fix:

```sh
sudo chown -R ubuntu ~/.wk-local
```

## Fallback (pre-flag wk-local only)

If `wk local up --help` does not list `--no-resource-limits`, use the old
workaround: unpack once, strip `mem_limit`/`cpus` from generated compose under
`~/.wk-local/configuration/`, then re-run with `--unpack-compose=false`. Prefer
upgrading wk-local so the flag is available — do **not** use sed as the primary
path when the flag exists.

## Verification

Confirm the stack is up (e.g. `wk local` status / service health), then follow
the **repo Makefile / README** for integration or functional tests that depend
on the stack — do not invent health checks or test commands.
