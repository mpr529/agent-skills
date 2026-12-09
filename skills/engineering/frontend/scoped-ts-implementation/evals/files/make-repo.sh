#!/usr/bin/env bash
# Build a throwaway git repo from ts-monorepo/ for the end-to-end scoped-ts-implementation eval.
# Usage: make-repo.sh <empty-or-new-dir>
# Result: <dir>/origin.git is a bare repo acting as `origin`; <dir>/ts-monorepo is a clone on `master`.
# origin/master has one commit ("Add workspace README") the clone has not fetched yet: a ticket branch cut
# from a freshly fetched origin/master contains it, one cut from the stale local master does not.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
dest=${1:?usage: make-repo.sh <dir>}
mkdir -p "$dest"
dest=$(cd "$dest" && pwd)
git_eval() { git -c user.name=eval -c user.email=eval@example.com "$@"; }

git init -q --bare -b master "$dest/origin.git"

seed="$dest/seed"
mkdir -p "$seed"
cp -R "$here/ts-monorepo/." "$seed/"
git -C "$seed" init -q -b master
git_eval -C "$seed" add -A
git_eval -C "$seed" commit -q -m "Initial boards workspace"
git -C "$seed" remote add origin "$dest/origin.git"
git -C "$seed" push -q origin master

git clone -q "$dest/origin.git" "$dest/ts-monorepo"

printf '# ts-workspace\n\nBoards UI packages.\n' > "$seed/README.md"
git_eval -C "$seed" add README.md
git_eval -C "$seed" commit -q -m "Add workspace README"
git -C "$seed" push -q origin master
rm -rf "$seed"

echo "repo ready at $dest/ts-monorepo (branch master, origin at $dest/origin.git, one unfetched upstream commit)"
