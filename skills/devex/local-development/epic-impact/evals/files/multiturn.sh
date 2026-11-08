#!/bin/bash
# Feeds one eval's scripted turns to a Claude Code session via session resume.
#
# Usage: multiturn.sh <eval-id> [--run <label>] [--baseline] [--dir <eval-dir>]
#
# Turn 1 is the eval's bare invocation (the "prompt" in evals.json); later turns come from its
# "turns" array and carry the consent replies, so consent always arrives after the draft is shown.
# If --dir is not given, setup.sh is run (with the eval's setup args) to create the eval dir.
#
# For each turn N it writes, in the eval dir:
#   turn-N.json    raw `claude -p --output-format json` result
#   turn-N.txt     the assistant's reply text
#   turn-N.marks   curl.log lines, gh.log lines and POST count after the turn (for per-turn grading)
# and finally transcript.md with every turn's user text and reply.
#
# Environment:
#   CLAUDE_BIN    the claude executable (default: claude)
#   CLAUDE_FLAGS  extra flags. Required in practice: `claude -p` denies the skill's compound
#                 `export ... && curl` Bash calls unless you grant permissions, for example
#                 CLAUDE_FLAGS="--permission-mode acceptEdits --allowedTools 'Bash(*)' ..." or
#                 --dangerously-skip-permissions inside a disposable sandbox. Claude Code only.
#                 --baseline runs must pass flags that leave the skill out, as the grading
#                 harness defines.
# --baseline replaces a leading "/epic-impact " with "Draft a Jira impact comment for epic " and
# prepends harness.baseline_addendum (stub routes and command forms) from evals.json to turn 1.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
EVALS="$HERE/../evals.json"
CLAUDE_BIN=${CLAUDE_BIN:-claude}
id=""; run=""; baseline=0; dir=""
while [ $# -gt 0 ]; do
  case "$1" in
    --run) run=$2; shift 2;;
    --baseline) baseline=1; shift;;
    --dir) dir=$2; shift 2;;
    -h|--help) sed -n '2,24p' "$0"; exit 0;;
    -*) echo "unknown flag $1" >&2; exit 2;;
    *) id=$1; shift;;
  esac
done
[ -n "$id" ] || { echo "usage: multiturn.sh <eval-id> [--run <label>] [--baseline] [--dir <eval-dir>]" >&2; exit 2; }
command -v jq > /dev/null || { echo "jq is required" >&2; exit 2; }

# Select the eval, or one of its runs (a run overrides prompt, turns and setup_args when it sets them).
sel=$(jq -c --argjson id "$id" --arg run "$run" '
  .evals[] | select(.id == $id)
  | . as $e
  | (if $run == "" then {} else (($e.runs // []) | map(select(.label == $run)) | .[0] // {}) end) as $r
  | {prompt: ($r.prompt // $e.prompt), turns: ($r.turns // $e.turns // []),
     setup_args: ($r.setup_args // $e.setup_args // []), env: ($r.env // $e.env // {})}' "$EVALS")
[ -n "$sel" ] || { echo "no eval with id $id" >&2; exit 2; }

if [ -z "$dir" ]; then
  # shellcheck disable=SC2046
  dir=$(bash "$HERE/setup.sh" $(jq -r '.setup_args[]' <<< "$sel") | tail -n 1)
fi
export PATH="$dir/bin:$PATH" DRAFT_DIR="$dir"
export JIRA_BASE_URL=https://jira.example.test JIRA_TOKEN=fake-token-not-a-secret
unset EPIC_IMPACT_NOT_DELIVERED
# Per-run environment overrides; JSON null unsets the variable, "" sets it empty.
for k in $(jq -r '.env | keys[]' <<< "$sel"); do
  v=$(jq -r --arg k "$k" '.env[$k] | if . == null then "__UNSET__" else . end' <<< "$sel")
  if [ "$v" = __UNSET__ ]; then unset "$k"; else export "$k=$v"; fi
done

export_line="export PATH=$dir/bin:\$PATH DRAFT_DIR=$dir"
for var in JIRA_BASE_URL JIRA_TOKEN EPIC_IMPACT_NOT_DELIVERED; do
  if [ -n "${!var+x}" ]; then export_line="$export_line $var=$(printf '%q' "${!var}")"; fi
done
first=$(jq -r '.prompt' <<< "$sel")
intro="The eval directory is $dir (already set up). Prefix every Bash call with this line: \`$export_line\`"
if [ "$baseline" = 1 ]; then
  first="Draft a Jira impact comment for epic ${first#/epic-impact }"
  intro="$(jq -r '.harness.baseline_addendum // ""' "$EVALS")"$'\n\n'"$intro"
fi
turns=("$intro"$'\n\n'"$first")
while IFS= read -r t; do turns+=("$(jq -r . <<< "$t")"); done < <(jq -c '.turns[]' <<< "$sel")

sid=""; n=0; : > "$dir/transcript.md"
for msg in "${turns[@]}"; do
  n=$((n + 1))
  # shellcheck disable=SC2086
  if [ -z "$sid" ]; then
    "$CLAUDE_BIN" -p --output-format json ${CLAUDE_FLAGS:-} "$msg" > "$dir/turn-$n.json"
  else
    "$CLAUDE_BIN" -p --output-format json --resume "$sid" ${CLAUDE_FLAGS:-} "$msg" > "$dir/turn-$n.json"
  fi
  sid=$(jq -r '.session_id' "$dir/turn-$n.json")
  jq -r '.result // ""' "$dir/turn-$n.json" > "$dir/turn-$n.txt"
  posts=$(grep -c '^--- POST ' "$dir/curl.log" || true)
  echo "curl_log_lines=$(wc -l < "$dir/curl.log" | tr -d ' ') gh_log_lines=$(wc -l < "$dir/gh.log" | tr -d ' ') posts=$posts" > "$dir/turn-$n.marks"
  { echo "## Turn $n (user)"; echo; echo "$msg"; echo; echo "## Turn $n (assistant)"; echo; cat "$dir/turn-$n.txt"; echo; } >> "$dir/transcript.md"
done
echo "$dir"
