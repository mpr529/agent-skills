#!/bin/bash
# Usage: bash evals/files/setup.sh
# Creates a temp dir with the fake curl and writes its config. Prints the dir as the last line.
# Each eval then prefixes Bash calls with:
#   export PATH=<dir>/bin:$PATH JIRA_BASE_URL=https://jira.example.test JIRA_TOKEN=fake-token-not-a-secret
# Every call the fake curl serves is logged to <dir>/curl.log.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
DIR=$(mktemp -d "${TMPDIR:-/tmp}/epic-impact-eval.XXXXXX")
mkdir -p "$DIR/bin"
cp "$HERE/bin/curl" "$DIR/bin/curl"
chmod 755 "$DIR/bin/curl"
: > "$DIR/curl.log"
printf "FIXTURE_DIR='%s'\nLOG_FILE='%s'\nTOKEN=fake-token-not-a-secret\nJIRA_HOST=jira.example.test\n" \
  "$HERE/jira" "$DIR/curl.log" > "$DIR/bin/stub.conf"
echo "$DIR"
