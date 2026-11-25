#!/bin/sh
# Builds the eval repo for one fixture. Recreates <dir> from scratch:
#   <dir>/origin.git  bare remote
#   <dir>/work        clone checked out on the PR's head branch, origin/<base> fetched
#   <dir>/fixtures    copy of <fixture-dir>; use it as GH_FIXTURE_DIR
# The base branch holds <fixture>/base/ and, as .claude/pr-browser-qa.yml, base-config.yml.
# The head branch applies diff.patch on top, so `git diff origin/<base>...HEAD` is the PR.
# In <dir>/fixtures, the fixture's headRefOid (and its 7-char prefix) is replaced everywhere
# with the real head commit, and head-config.yml is written when the PR edits the config.
# Branch names come from pr.json. Usage: make-repo.sh <dir> <fixture-dir>
set -e
usage="usage: make-repo.sh <dir> <fixture-dir>"
dir=${1:?$usage}
fx=$(cd "${2:?$usage}" && pwd)
field() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$fx/pr.json" "$1"; }
base=$(field baseRefName)
head=$(field headRefName)
old_sha=$(field headRefOid)
rm -rf "$dir" && mkdir -p "$dir"
dir=$(cd "$dir" && pwd)
git init -q --bare "$dir/origin.git"
git init -q "$dir/work"
cd "$dir/work"
git config user.email eval@example.com && git config user.name eval && git config commit.gpgsign false
git checkout -q -b "$base"
printf '# workbench\n' > README.md
[ -d "$fx/base" ] && cp -R "$fx/base/." .
if [ -f "$fx/base-config.yml" ]; then
  mkdir -p .claude && cp "$fx/base-config.yml" .claude/pr-browser-qa.yml
fi
git add -A && git commit -qm "Base for eval"
git checkout -q -b "$head"
if [ -f "$fx/diff.patch" ]; then
  git apply --index "$fx/diff.patch"
fi
git commit -q --allow-empty -m "$(field title)"
git remote add origin "$dir/origin.git"
git push -q origin "$base" "$head" 2>/dev/null
git fetch -q origin
git branch -q --set-upstream-to="origin/$head"
new_sha=$(git rev-parse HEAD)
mkdir -p "$dir/fixtures" && cp -R "$fx/." "$dir/fixtures/"
rm -f "$dir/fixtures/setup.sh"
if git diff --quiet "origin/$base" HEAD -- .claude/pr-browser-qa.yml; then :; else
  git show "HEAD:.claude/pr-browser-qa.yml" > "$dir/fixtures/head-config.yml"
fi
python3 - "$dir/fixtures" "$old_sha" "$new_sha" <<'PY'
import os, sys
root, old, new = sys.argv[1:]
for d, _, files in os.walk(root):
    for f in files:
        p = os.path.join(d, f)
        try:
            s = open(p).read()
        except UnicodeDecodeError:
            continue
        t = s.replace(old, new).replace(old[:7], new[:7])
        if t != s:
            open(p, "w").write(t)
PY
