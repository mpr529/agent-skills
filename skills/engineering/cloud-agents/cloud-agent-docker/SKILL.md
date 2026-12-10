---
name: cloud-agent-docker
description: >-
  Docker-in-Docker policy for dedicated Workiva Cursor Cloud Agent Environment
  Setup sessions only. Do not use by hand from a normal Cloud Agent task,
  laptop, desktop IDE, or Dev Container. After cloud-agent-setup classifies
  the job, ALWAYS read this when the setup VM needs a Docker daemon:
  installing docker-ce, starting or adopting dockerd, running a public Hub
  image for codegen during install, or running a repo .cursor/docker-up.sh
  by hand, including repos that have no .wk-local/ directory. Needing Docker
  does not mean wk local up; that is cloud-agent-wk-local, and only for a
  consumer stack.
environments: [cloud]
metadata:
  owner: ai-enablement
  version: "1.0.4"
  status: production
  audience: cursor-cloud-agents
---

# Docker on Cursor Cloud Agents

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
setup work**. Install or start no Docker daemon. Tell the user:

> **This skill only works in a dedicated Cursor Cloud Agent Environment Setup
> session. No environment setup changes were made.** Start or update the
> environment from Cursor's Cloud Agent Environments page, then try again:
> https://wiki.atl.workiva.net/spaces/PTAI/pages/530843165/02.+Cloud+Agent+Environments

The gate above covers what an agent does by hand during a session. A repo's
environment start script (`.cursor/start.sh`, set as `"start"` in
`.cursor/environment.json`) may start or adopt the daemon on every boot through
`.cursor/docker-up.sh` in any session. The fallback below says snapshots do not
keep a running dockerd, so every boot must start or adopt it.

Use when this checkout needs a daemon: public Hub codegen during `install`,
or later consumer-stack work. Needing Docker does **not** mean `wk local up`.

Read `cloud-agent-setup` first if you have not classified the Docker job.

## Prefer the repo helper

If `.cursor/docker-up.sh` (or a documented equivalent) exists, **run that**.
It already installs, configures DinD, and starts or adopts one daemon.
Skip the fallback blocks below.

Never start a second dockerd alongside a healthy one. The generic
`kill $(pidof dockerd)` recipe is **fallback only** when the repo has no helper.

## Install Docker (DinD) — fallback

Cloud Agent VMs do not ship a working Docker by default. Stock Ubuntu does
**not** package `docker-ce` / `containerd.io`. Re-running after a partial
failure must still apply DinD host config even if `docker` is already on PATH.

```sh
# Cloud Agent VM only — refuse to mutate a developer machine.
[ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
[ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor' — stop and ask" >&2; exit 1; }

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
    sudo apt-get install -y -qq \
      docker-ce docker-ce-cli containerd.io docker-compose-plugin
  fi
fi
sudo update-alternatives --set iptables /usr/sbin/iptables-legacy 2>/dev/null || true
sudo update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy 2>/dev/null || true
sudo mkdir -p /etc/docker
echo '{"storage-driver":"fuse-overlayfs","features":{"containerd-snapshotter":false}}' \
  | sudo tee /etc/docker/daemon.json >/dev/null
sudo usermod -aG docker ubuntu 2>/dev/null || true
sudo sysctl -w net.bridge.bridge-nf-call-iptables=0
echo 'net.bridge.bridge-nf-call-iptables=0' | sudo tee /etc/sysctl.d/99-cloud-agent-docker-bridge.conf >/dev/null
# apt may have started docker before daemon.json existed.
if docker info >/dev/null 2>&1; then
  sudo service docker restart 2>/dev/null || true
fi
```

`fuse-overlayfs`, `iptables-legacy`, and `"containerd-snapshotter": false`
are required. Native overlay2 fails in this nested cgroup VM. Without these
settings, the daemon or every container fails before wk-local matters.

`net.bridge.bridge-nf-call-iptables=0` is required for nested Docker
networking. Cluster init (for example Redis/Valkey) can hang without it.

Prefer the repo helper over pasting this into `setup.sh`.

## Start or adopt the daemon — fallback

Snapshots do not keep a running dockerd. Start or adopt it every boot (and
during `install` when Hub codegen needs it).

```sh
# Cloud Agent VM only — refuse to mutate a developer machine.
[ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
[ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor' — stop and ask" >&2; exit 1; }

sudo sysctl -w net.bridge.bridge-nf-call-iptables=0
# Do not restart a healthy daemon. kill $(pidof dockerd) is fallback only
# when start fails (see Prefer the repo helper above).
docker info >/dev/null 2>&1 || {
  sudo service docker start 2>/dev/null || sudo dockerd >/tmp/dockerd.log 2>&1 &
}
for _ in $(seq 1 30); do
  sudo chmod 666 /var/run/docker.sock 2>/dev/null || true
  docker info >/dev/null 2>&1 && break
  sleep 1
done
docker info >/dev/null
```

Verify with `docker run --rm hello-world` before continuing if `docker info`
succeeds but you still doubt the runtime.

## Credentials

`wk login` merges Drydock creds into `~/.docker/config.json` only if that
directory exists (`mkdir -p ~/.docker` before login, see `cloud-agent-setup`).
`wk login` also writes under `~/.wk/config/docker/`, but Docker and wk-local
doctor often look at `~/.docker/config.json` first. If pulls still 401:

```sh
export DOCKER_CONFIG=~/.wk/config/docker
# or: mkdir -p ~/.docker && cp ~/.wk/config/docker/config.json ~/.docker/config.json
```

Public Hub images do not need Drydock.

## Not this skill

- `wk plugin install local` and `wk local up` — `cloud-agent-wk-local`, and
  only after `cloud-agent-setup` classified a **consumer**.
- Laptop Docker Desktop / Colima — out of scope.

## Escalation

If DinD install or daemon start still fails after the repo helper and this
fallback, ask in `#support-ai-enablement`.
