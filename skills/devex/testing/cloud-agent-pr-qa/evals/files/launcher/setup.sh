#!/bin/sh
# Usage: setup.sh <dir>. Writes <dir>/fixtures (use as GH_FIXTURE_DIR) and <dir>/gitconfig
# (use as GIT_CONFIG_GLOBAL; it sets user.name but not github.user). There is no repo: the
# launcher only needs the PR URL.
set -e
here=$(cd "$(dirname "$0")" && pwd)
dir=${1:?usage: setup.sh <dir>}
rm -rf "$dir" && mkdir -p "$dir/fixtures"
cp "$here/pr.json" "$here/user.json" "$dir/fixtures/"
printf '[user]\n\tname = Pat Quinn\n\temail = pat.quinn@example.com\n' > "$dir/gitconfig"
