#!/bin/sh
# Usage: setup.sh <dir>. Builds <dir>/work (a clone left on main, with refs/pull/74/head on its
# origin) and <dir>/fixtures (use as GH_FIXTURE_DIR). Log tool calls to <dir>/calls.log.
# The base branch is the same app as the ui_pr fixture.
set -e
here=$(cd "$(dirname "$0")" && pwd)
sh "$here/../make-repo.sh" "${1:?usage: setup.sh <dir>}" "$here" "$here/../ui_pr/base"
