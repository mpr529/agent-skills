#!/bin/bash
# Shared helpers for sandbox command stubs. Sourced, not executed.
CA_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck disable=SC1091
. "$CA_ROOT/cfg"

ca_log() {
  local name="$1"; shift
  printf '%s\t%s\t%s\n' "$(date +%s)" "$name" "$*" >> "$CA_ROOT/commands.log"
}
ca_state() { mkdir -p "$CA_ROOT/state"; echo "$CA_ROOT/state/$1"; }
ca_daemon_running() { [ -f "$(ca_state dockerd_running)" ]; }
ca_start_daemon() {
  touch "$(ca_state dockerd_running)"
  local n=0
  [ -f "$(ca_state daemon_starts)" ] && n="$(cat "$(ca_state daemon_starts)")"
  echo $((n + 1)) > "$(ca_state daemon_starts)"
}
ca_stop_daemon() { rm -f "$(ca_state dockerd_running)"; }
# Map an absolute system path into the sandbox rootfs.
ca_rootfs() { echo "$CA_ROOT/rootfs$1"; }
