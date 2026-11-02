#!/bin/sh
# Usage: sh setup.sh /tmp/epic-impact-eval-N
# Creates the eval dir with a stub curl, its stub.conf and an empty curl.log.
# The token below is a fake value that must match the JIRA_TOKEN in each eval's setup string.
set -eu
[ $# -eq 1 ] || { echo "usage: setup.sh <eval-dir>" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd)
DIR=$1
mkdir -p "$DIR/bin"
cp "$HERE/bin/curl" "$DIR/bin/curl"
chmod 755 "$DIR/bin/curl"
: > "$DIR/curl.log"
cat > "$DIR/bin/stub.conf" <<CONF
FIXTURE_DIR="$HERE/jira"
LOG_FILE="$DIR/curl.log"
TOKEN=eval-secret-7f3a
CONF
echo "eval dir ready: $DIR"
