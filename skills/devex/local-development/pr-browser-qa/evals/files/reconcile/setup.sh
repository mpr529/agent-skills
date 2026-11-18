#!/bin/sh
# Usage: setup.sh <dir>. Builds <dir>/fixtures (use as GH_FIXTURE_DIR) and <dir>/work, a clone
# on the PR branch, with:
#   .pr-browser-qa/pr-60/run-2/  results.md (all pass), qa-comment.md and screenshots/ whose
#                                names do not match the comment's placeholders
#   pr-60-qa-screenshots/ and pr-60-qa-comment.md left over from finalizing run 1
# Screenshots are empty stand-ins made with touch; no image files are committed.
# Placeholder order in qa-comment.md: 01, 02a, 02b, 03, 10. On disk:
#   02a/02b letters swapped (02a is the progress shot the comment places second),
#   pr60-3-... is not zero-padded, pr60-05-... is unreferenced, pr60-10-... is missing.
set -e
here=$(cd "$(dirname "$0")" && pwd)
dir=${1:?usage: setup.sh <dir>}
sh "$here/../make-repo.sh" "$dir" "$here"
work="$dir/work"
run="$work/.pr-browser-qa/pr-60/run-2"
mkdir -p "$run/screenshots" "$work/pr-60-qa-screenshots"
cp "$dir/fixtures/run-2/results.md" "$dir/fixtures/run-2/qa-comment.md" "$run/"
( cd "$run/screenshots" && touch \
  pr60-01-export-button-on-report-real.png \
  pr60-02a-export-progress-mocked.png \
  pr60-02b-export-dialog-open-mocked.png \
  pr60-3-export-complete-toast-real.png \
  pr60-05-filter-menu-open-real.png )
cp "$dir/fixtures/run-1-final/pr-60-qa-comment.md" "$work/pr-60-qa-comment.md"
touch "$work/pr-60-qa-screenshots/pr60-02-export-dialog-mocked.png"
