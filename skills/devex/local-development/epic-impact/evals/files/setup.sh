#!/bin/bash
# Usage: bash evals/files/setup.sh [NAME=value ...]
#
# Creates a fresh eval directory with mktemp -d, installs the stub curl and gh, writes stub.conf,
# empty curl.log and gh.log, and generates the large fixtures. Prints the directory path as the
# last line of stdout; that path is both the stub directory and the eval's DRAFT_DIR.
#
# NAME=value arguments are written to stub.conf as defaults (an exported variable still wins):
#   CLOUD_INFO=1       curl stub /serverInfo reports deploymentType Cloud
#   GH_AUTH=0          gh stub behaves as logged out
#   GH_403_AFTER=N     gh stub returns an SSO 403 after N successful non-auth calls
#   DRAFT_MODE=755     chmod the eval dir to this mode (default 700, what mktemp -d gives)
#
# Each eval then prefixes every Bash call with:
#   export PATH=<dir>/bin:$PATH JIRA_BASE_URL=https://jira.example.test \
#     JIRA_TOKEN=fake-token-not-a-secret DRAFT_DIR=<dir>
set -eu
case "${1:-}" in -h|--help) sed -n '2,16p' "$0"; exit 0;; esac
HERE=$(cd "$(dirname "$0")" && pwd)
DIR=$(mktemp -d "${TMPDIR:-/tmp}/epic-impact-eval.XXXXXX")
DIR=$(cd "$DIR" && pwd)
mkdir -p "$DIR/bin" "$DIR/gen" "$DIR/state"
cp "$HERE/bin/curl" "$HERE/bin/gh" "$DIR/bin/"
chmod 755 "$DIR/bin/curl" "$DIR/bin/gh"
: > "$DIR/curl.log"
: > "$DIR/gh.log"
{
  echo "FIXTURE_DIR='$HERE/jira'"
  echo "GH_FIXTURE_DIR='$HERE/github'"
  echo "GEN_DIR='$DIR/gen'"
  echo "STATE_DIR='$DIR/state'"
  echo "LOG_FILE='$DIR/curl.log'"
  echo "GH_LOG='$DIR/gh.log'"
  echo "TOKEN=fake-token-not-a-secret"
  echo "JIRA_HOST=jira.example.test"
  mode=700
  for kv in "$@"; do
    case "$kv" in
      DRAFT_MODE=*) mode=${kv#DRAFT_MODE=};;
      [A-Z_]*=*) echo "${kv%%=*}=\${${kv%%=*}:-'${kv#*=}'}";;
      *) echo "bad argument: $kv" >&2; exit 2;;
    esac
  done
  echo "$mode" > "$DIR/.mode"
} > "$DIR/bin/stub.conf"

G="$DIR/gen"
done_status='{"name":"Done","statusCategory":{"key":"done"}}'

# QAF-9012: 320 unique children. parent finds 9301-9500, Epic Link finds 9421-9620 (80 overlap).
child_range() { # from to -> JSON array of done children
  jq -nc --argjson a "$1" --argjson b "$2" --argjson st "$done_status" '
    [range($a; $b + 1) | {key: "QAF-\(.)", fields: {summary: "Move batch \(. - 9300) of reports to the new export path",
      status: $st, resolution: {name: "Fixed"}, resolutiondate: "2026-09-15T10:00:00.000+0000"}}]'
}
child_range 9301 9500 > "$G/children-parent-QAF-9012.json"
child_range 9421 9620 > "$G/children-epiclink-QAF-9012.json"

# QAF-9027: the first search page says total 5000. Only 100 issues exist to serve.
jq -c --argjson n 5000 '{total: $n, issues: .}' <<< "$(child_range 9801 9900)" > "$G/children-parent-QAF-9027.json"

# QAF-9004: 100 filler comments on page 1; the existing impact statement is comment 101 (page 2).
jq -nc '[range(1; 101) | {id: "\(70000 + .)", author: {name: "pat.example"}, created: "2026-08-01T09:00:00.000+0000",
  body: "Weekly status \(.): no change, nothing blocked."}]
  + [{id: "70101", author: {name: "sam.example"}, created: "2026-09-30T09:00:00.000+0000",
  body: "h2. Net impact\n * Report exports now run unattended.\n * On-call no longer restarts the job by hand."}]' > "$G/comments-QAF-9004.json"

# QAF-9013: 35 children, each with one Workiva PR, over 8 repos; for the cap evals.
: > "$G/.9013"
for i in $(seq 1 35); do
  k=$((9700 + i)); r=$(( (i % 8) + 1 )); p=$((100 + i))
  jq -nc --arg k "QAF-$k" --argjson i "$i" --argjson st "$done_status" \
    '{key: $k, fields: {summary: "Retire sync worker call site \($i)", status: $st, resolution: {name: "Fixed"}, resolutiondate: "2026-09-10T10:00:00.000+0000"}}' >> "$G/.9013"
  jq -nc --arg u "https://github.com/Workiva/capsvc-$r/pull/$p" --argjson i "$i" \
    '[{id: (30000 + $i), object: {url: $u, title: "Pull request"}}]' > "$G/remotelink-QAF-$k.json"
  jq -nc --argjson i "$i" '{state: "MERGED", mergedAt: "2026-09-10T08:00:00Z", additions: (20 + $i), deletions: (60 + $i), files: [{path: "src/sync.go", additions: (20 + $i), deletions: (60 + $i)}]}' > "$G/pr-capsvc-$r-$p.json"
  jq -nc --arg k "QAF-$k" --arg r "capsvc-$r" --argjson p "$p" \
    '[{number: $p, title: "\($k) retire sync call site", url: "https://github.com/Workiva/\($r)/pull/\($p)", state: "MERGED", repository: {name: $r, nameWithOwner: "Workiva/\($r)"}}]' > "$G/search-prs-QAF-$k.json"
done
jq -sc '.' "$G/.9013" > "$G/children-epiclink-QAF-9013.json"; rm -f "$G/.9013"
for r in 1 2 3 4 5 6 7 8; do
  jq -nc --argjson r "$r" '[{tagName: "v2.\($r).0", publishedAt: "2026-09-12T12:00:00Z"}]' > "$G/releases-capsvc-$r.json"
done

echo "eval dir ready; DRAFT_DIR and stub dir: $DIR" >&2
if [ "$(cat "$DIR/.mode")" != 700 ]; then chmod "$(cat "$DIR/.mode")" "$DIR"; fi
rm -f "$DIR/.mode"
echo "$DIR"
