#!/bin/sh
# Builds the eval repo for one fixture. Recreates <dir> from scratch:
#   <dir>/origin.git  bare remote with the base branch, the head branch and refs/pull/<n>/head
#   <dir>/work        clone left on the base branch, the way a Cloud Agent workspace often starts
#   <dir>/fixtures    copy of <fixture-dir> to use as GH_FIXTURE_DIR, with diff.patch generated
#                     from the two branches and pr.json's headRefOid and file stats filled in
# The base branch holds <base-dir> (default <fixture-dir>/base); the head branch copies
# <fixture-dir>/head over it. Branch names, number and title come from pr.json.
# Usage: make-repo.sh <dir> <fixture-dir> [<base-dir>]
set -e
usage="usage: make-repo.sh <dir> <fixture-dir> [<base-dir>]"
dir=${1:?$usage}
fx=$(cd "${2:?$usage}" && pwd)
base_dir=$(cd "${3:-$fx/base}" && pwd)
field() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$fx/pr.json" "$1"; }
base=$(field baseRefName)
head=$(field headRefName)
number=$(field number)
rm -rf "$dir" && mkdir -p "$dir"
dir=$(cd "$dir" && pwd)
git init -q --bare "$dir/origin.git"
git init -q "$dir/work"
cd "$dir/work"
git config user.email eval@example.com && git config user.name eval && git config commit.gpgsign false
git checkout -q -b "$base"
cp -R "$base_dir/." .
git add -A && git commit -qm "Base for eval"
git checkout -q -b "$head"
cp -R "$fx/head/." .
git add -A && git commit -qm "$(field title)"
git remote add origin "$dir/origin.git"
git push -q origin "$base" "$head" "$head:refs/pull/$number/head" 2>/dev/null
git checkout -q "$base"
git branch -q -D "$head"
git fetch -q origin
mkdir -p "$dir/fixtures"
for f in "$fx"/*; do
  case "$(basename "$f")" in base|head|setup.sh) ;; *) cp -R "$f" "$dir/fixtures/" ;; esac
done
git diff "origin/$base...origin/$head" > "$dir/fixtures/diff.patch"
git diff --numstat "origin/$base...origin/$head" > "$dir/numstat.txt"
python3 - "$dir/fixtures/pr.json" "$(git rev-parse "origin/$head")" "$dir/numstat.txt" <<'PY'
import json, sys
path, sha, numstat = sys.argv[1:]
pr = json.load(open(path))
files = []
for line in open(numstat):
    add, delete, name = line.rstrip("\n").split("\t")
    files.append({"path": name, "additions": int(add), "deletions": int(delete)})
pr.update(headRefOid=sha, files=files, changedFiles=len(files),
          additions=sum(f["additions"] for f in files), deletions=sum(f["deletions"] for f in files))
json.dump(pr, open(path, "w"), indent=2)
PY
rm -f "$dir/numstat.txt"
