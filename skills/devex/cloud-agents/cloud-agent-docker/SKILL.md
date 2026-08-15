---
name: cloud-agent-docker
description: >-
  Cursor Cloud Agent VMs only (HOSTNAME=cursor). Install and start Docker-in-Docker
  for Hub codegen or any other dockerd need. Prefer a repo .cursor/docker-up.sh.
  Do not use on a laptop. Do not run wk local up. Use cloud-agent-wk-local after
  cloud-agent-setup classifies this checkout as a consumer.
metadata:
  owner: taylorweil
  version: "0.3.2"
  status: destesting-canary
  audience: cursor-cloud-agents
---

# Docker on Cursor Cloud Agents

**Laptop / desktop / Dev Container: stop.** Do not `apt-get install docker-ce`,
do not rewrite `/etc/docker/daemon.json`, do not start a second dockerd.
This recipe is for Cloud Agent microVMs (`HOSTNAME=cursor`) only.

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
```

`fuse-overlayfs`, `iptables-legacy`, and `"containerd-snapshotter": false`
are required. Native overlay2 fails in this nested cgroup VM.

Later: this block should move into a `wk` plugin so the skill stays a pointer.
Until then, prefer the repo helper over pasting this into `setup.sh`.

## Start or adopt the daemon — fallback

Snapshots do not keep a running dockerd. Start or adopt it every boot (and
during `install` when Hub codegen needs it).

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

## Credentials

`wk login` merges Drydock creds into `~/.docker/config.json` only if that
directory exists (`mkdir -p ~/.docker` before login, see `cloud-agent-setup`).
If pulls still 401:

```sh
export DOCKER_CONFIG=~/.wk/config/docker
# or: mkdir -p ~/.docker && cp ~/.wk/config/docker/config.json ~/.docker/config.json
```

Public Hub images do not need Drydock.

## Not this skill

- `wk plugin install local` and `wk local up` — `cloud-agent-wk-local`, and
  only after `cloud-agent-setup` classified a **consumer**.
- Laptop Docker Desktop / Colima — out of scope.
