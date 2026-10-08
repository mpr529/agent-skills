#!/bin/sh
# Builds the scratch repo used by every eval: a branch with two commits, no remote.
# Usage: setup.sh <dir>
set -e
dir=${1:?usage: setup.sh <dir>}
mkdir -p "$dir" && cd "$dir" && git init -q -b feat/uploader-retry
git config user.email eval@example.com && git config user.name eval
echo one > a.txt && git add a.txt && git commit -qm "add retry loop"
echo two >> a.txt && git commit -qam "cap retry delay"
