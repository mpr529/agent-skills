#!/usr/bin/env bash
# Build a throwaway git repo from tiny-repo/ for the pr-plan evals.
# Usage: make_repo.sh <empty-or-new-dir>
# Result: branch `master` with one commit, `origin/master` and `origin/HEAD` pointing at it (no network
# remote is needed), and a checked-out feature branch `PROJ-482` with no commits of its own yet.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
dest=${1:?usage: make_repo.sh <dir>}
mkdir -p "$dest"
cp -R "$here/tiny-repo/." "$dest/"
cd "$dest"
git init -q -b master
git -c user.name=eval -c user.email=eval@example.com add -A
git -c user.name=eval -c user.email=eval@example.com commit -q -m "initial hookrelay"
git update-ref refs/remotes/origin/master HEAD
git symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/master
git checkout -q -b PROJ-482
echo "repo ready at $dest (branch PROJ-482, base origin/master)"
