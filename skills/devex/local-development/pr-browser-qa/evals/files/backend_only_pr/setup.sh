#!/bin/sh
# Usage: setup.sh <dir>. Builds <dir>/work (a clone on the PR branch with the PR applied and
# origin/main fetched) and <dir>/fixtures (use as GH_FIXTURE_DIR). Log gh calls to <dir>/calls.log.
set -e
here=$(cd "$(dirname "$0")" && pwd)
sh "$here/../make-repo.sh" "${1:?usage: setup.sh <dir>}" "$here"
