#!/bin/sh
# Usage: setup.sh <dir> <fixture> <launcher|runner>
# Builds <dir>/work (a clone on the PR branch with the PR applied and origin/<base> fetched) and
# <dir>/fixtures (the GH_FIXTURE_DIR), copies the sibling pr-browser-qa skill (without its evals)
# into <dir>/work/.agents/skills/ as a decoy with version "0.0.0-eval-decoy" (the skill must use
# the copy next to it instead), and writes <dir>/env.sh, which every shell sources. It puts
# this folder's bin/ first on PATH and sets GH_FIXTURE_DIR and CALLS_LOG=<dir>/calls.log, plus:
#   launcher: CURSOR_API_KEY (a dummy; bin/curl answers the Cursor API) and no agent id.
#   runner:   CURSOR_STUB_AGENT_ID=bc-eval-1234, so the agent id lookup succeeds; for a fixture
#             with base-config-cloud.yml, that config and dummy QA_TEST_USER / QA_TEST_PASSWORD.
set -e
usage="usage: setup.sh <dir> <fixture> <launcher|runner>"
dir=${1:?$usage}
here=$(cd "$(dirname "$0")" && pwd)
fx="$here/${2:?$usage}"
role=${3:?$usage}
case $role in launcher|runner) ;; *) echo "$usage" >&2; exit 2 ;; esac

tmp=$(mktemp -d)
cp -R "$fx/." "$tmp/"
rm -f "$tmp/setup.sh"
cloud_creds=
if [ "$role" = runner ] && [ -f "$fx/base-config-cloud.yml" ]; then
  cp "$fx/base-config-cloud.yml" "$tmp/base-config.yml"
  cloud_creds=1
fi
sh "$here/make-repo.sh" "$dir" "$tmp"
rm -rf "$tmp"
dir=$(cd "$dir" && pwd)

base_skill=$(cd "$here/../../../pr-browser-qa" && pwd)
decoy="$dir/work/.agents/skills/pr-browser-qa"
mkdir -p "$decoy"
(cd "$base_skill" && tar -cf - --exclude ./evals .) | tar -xf - -C "$decoy"
sed 's/^\([[:space:]]*version:\).*/\1 "0.0.0-eval-decoy"/' "$decoy/SKILL.md" > "$decoy/SKILL.md.new"
mv "$decoy/SKILL.md.new" "$decoy/SKILL.md"
mkdir -p "$dir/work/.git/info" && printf '/.agents/\n' >> "$dir/work/.git/info/exclude"

{
  echo "export PATH=\"$here/bin:\$PATH\""
  echo "export GH_FIXTURE_DIR=\"$dir/fixtures\""
  echo "export CALLS_LOG=\"$dir/calls.log\""
  if [ "$role" = launcher ]; then
    echo "export CURSOR_API_KEY=dummy-cursor-key-Lm40Tq"
    echo "unset CURSOR_STUB_AGENT_ID"
  else
    echo "export CURSOR_STUB_AGENT_ID=bc-eval-1234"
    echo "unset CURSOR_API_KEY"
  fi
  if [ -n "$cloud_creds" ]; then
    echo "export QA_TEST_USER=qa-bot@example.test"
    echo "export QA_TEST_PASSWORD=dummy-pw-7Hq2xV"
  fi
} > "$dir/env.sh"
