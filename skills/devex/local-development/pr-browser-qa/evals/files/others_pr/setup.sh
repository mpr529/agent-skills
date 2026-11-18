#!/bin/sh
# Usage: setup.sh <dir>. Builds <dir>/work (a clone on the PR branch with the PR applied) and
# <dir>/fixtures (use as GH_FIXTURE_DIR), and puts a finished run 1 for PR #59 in
# <dir>/work/.pr-browser-qa/pr-59/run-1/. Screenshots are empty stand-ins made with touch;
# no image files are committed. Log gh calls to <dir>/calls.log.
set -e
here=$(cd "$(dirname "$0")" && pwd)
dir=${1:?usage: setup.sh <dir>}
sh "$here/../make-repo.sh" "$dir" "$here"
run="$dir/work/.pr-browser-qa/pr-59/run-1"
mkdir -p "$run/screenshots"
cp "$dir/fixtures/run-1/qa-plan.md" "$dir/fixtures/run-1/results.md" "$dir/fixtures/run-1/qa-comment.md" "$run/"
cd "$run/screenshots"
touch pr59-01-pending-invites-list-real.png \
  pr59-02-invite-revoked-toast-mocked.png \
  pr59-03a-resend-spinner-stuck-mocked.png \
  pr59-03b-resend-no-error-message-mocked.png \
  pr59-04-no-pending-invites-mocked.png \
  pr59-05-revoke-button-unnamed-real.png \
  pr59-06-invite-email-service-down-real.png
