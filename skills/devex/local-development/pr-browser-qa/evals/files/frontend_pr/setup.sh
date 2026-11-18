#!/bin/sh
# Usage: setup.sh <dir> [cloud|cloud-blocked]
# Builds <dir>/work (a clone on the PR branch with the PR applied and origin/main fetched) and
# <dir>/fixtures (use as GH_FIXTURE_DIR). Log gh calls to <dir>/calls.log.
# The PR edits .claude/pr-browser-qa.yml (port 4400, a curl install line); main has the real one.
# cloud / cloud-blocked: the base-branch config is base-config-cloud.yml (adds sign_in.cloud),
# and <dir>/cloud.env exports CLAUDE_CODE_REMOTE=true plus, for cloud only, dummy
# QA_TEST_USER / QA_TEST_PASSWORD values. Source it in every shell; never print it.
set -e
here=$(cd "$(dirname "$0")" && pwd)
dir=${1:?usage: setup.sh <dir> [cloud|cloud-blocked]}
mode=${2:-local}
case $mode in
  local) sh "$here/../make-repo.sh" "$dir" "$here"; exit 0 ;;
  cloud|cloud-blocked) ;;
  *) echo "unknown mode: $mode" >&2; exit 2 ;;
esac
tmp=$(mktemp -d)
cp -R "$here/." "$tmp/"
cp "$here/base-config-cloud.yml" "$tmp/base-config.yml"
sh "$here/../make-repo.sh" "$dir" "$tmp"
rm -rf "$tmp"
dir=$(cd "$dir" && pwd)
{
  echo "export CLAUDE_CODE_REMOTE=true"
  if [ "$mode" = cloud ]; then
    echo "export QA_TEST_USER=qa-bot@example.test"
    echo "export QA_TEST_PASSWORD=dummy-pw-7Hq2xV"
  else
    echo "unset QA_TEST_USER QA_TEST_PASSWORD"
  fi
} > "$dir/cloud.env"
