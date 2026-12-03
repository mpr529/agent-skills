#!/bin/sh
# Usage: setup.sh <dir>. Builds <dir>/work (a clone left on main, with refs/pull/73/head on its
# origin) and <dir>/fixtures (use as GH_FIXTURE_DIR). Log tool calls to <dir>/calls.log.
set -e
here=$(cd "$(dirname "$0")" && pwd)
sh "$here/../make-repo.sh" "${1:?usage: setup.sh <dir>}" "$here"
