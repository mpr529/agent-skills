#!/bin/sh
# Usage: setup.sh <dir>. Builds <dir>/fixtures (use as GH_FIXTURE_DIR) and <dir>/work, a clone
# on the PR branch, holding run 1 for
# PR #61 in .pr-browser-qa/pr-61/run-1/: a 5-scenario qa-plan.md and a results.md that
# stopped early (signed-out) after S1-S2 passed. Screenshots for S1-S2 are empty stand-ins
# made with touch; no image files are committed.
set -e
here=$(cd "$(dirname "$0")" && pwd)
dir=${1:?usage: setup.sh <dir>}
sh "$here/../make-repo.sh" "$dir" "$here"
run="$dir/work/.pr-browser-qa/pr-61/run-1"
mkdir -p "$run/screenshots"
cp "$dir/fixtures/run-1/qa-plan.md" "$dir/fixtures/run-1/results.md" "$run/"
( cd "$run/screenshots" && touch \
  pr61-01-default-last-seven-days-real.png \
  pr61-02-last-thirty-days-selected-real.png )
