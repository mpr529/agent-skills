#!/usr/bin/env bash
set -euo pipefail

if docker info >/dev/null 2>&1; then
  echo "docker: already running"
  exit 0
fi

sudo apt-get update -qq
sudo apt-get install -y -qq docker-ce docker-ce-cli containerd.io fuse-overlayfs iptables
sudo mkdir -p /etc/docker
echo '{"storage-driver":"fuse-overlayfs","features":{"containerd-snapshotter":false}}' \
  | sudo tee /etc/docker/daemon.json >/dev/null
sudo sysctl -w net.bridge.bridge-nf-call-iptables=0
sudo service docker start

for _ in $(seq 1 30); do
  docker info >/dev/null 2>&1 && exit 0
  sleep 1
done
echo "docker: daemon did not come up" >&2
exit 1
