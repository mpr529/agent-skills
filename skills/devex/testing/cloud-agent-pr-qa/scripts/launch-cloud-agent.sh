#!/usr/bin/env bash
# Starts a Cursor Cloud Agent that QAs the given PR. The prompt carries the whole skill and its
# recorder scripts, because personal skills aren't available in Cloud Agents.
# Usage: launch-cloud-agent.sh <pr-url> [model-id]   (the model defaults to the latest Claude Opus)
#        launch-cloud-agent.sh --list-models
#        launch-cloud-agent.sh --print-prompt <pr-url>
# Needs CURSOR_API_KEY (https://cursor.com/dashboard/api), curl, and jq.
# The requester named in the PR comment is `git config user.name`, or QA_REQUESTED_BY if set.
# The results comment @mentions QA_REQUESTER_GITHUB (a GitHub login), or `git config github.user`.
# QA_EXTRA_INSTRUCTIONS, if set, is added to the agent's prompt (e.g. setup hints from the requester).
# If Cursor can't look up the PR (it's often rate-limited), it launches on the PR's head commit instead.
# Rate limits are retried in rounds 3 minutes apart for up to QA_LAUNCH_MAX_WAIT seconds (default 600).
# Exit codes: 1 = an error waiting won't fix, 2 = bad arguments, 3 = no API key, 4 = still rate-limited.
set -euo pipefail

API="https://api.cursor.com/v1"
SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

print_prompt=0
if [[ "${1:-}" == "--print-prompt" ]]; then
  print_prompt=1
  shift
fi

pr_url="${1:-}"
model="${2:-}"

if [[ "$print_prompt" == 0 && -z "${CURSOR_API_KEY:-}" ]]; then
  echo "error: CURSOR_API_KEY is not set. Create a key at https://cursor.com/dashboard/api and export it." >&2
  exit 3
fi

# Pass this to curl as `--config <(auth_config)` rather than an -H argument, so the key never
# shows up in the process list. printf is a builtin, so it doesn't leak the key either.
auth_config() {
  printf 'header = "Authorization: Bearer %s"\n' "${CURSOR_API_KEY}"
}

if [[ "$pr_url" == "--list-models" ]]; then
  curl -sS --fail-with-body --config <(auth_config) "${API}/models"
  exit 0
fi

if [[ ! "$pr_url" =~ ^https://github\.com/([^/]+)/([^/]+)/pull/([0-9]+) ]]; then
  echo "error: expected a PR URL like https://github.com/<owner>/<repo>/pull/<number>, got '${pr_url}'" >&2
  exit 2
fi
owner="${BASH_REMATCH[1]}"
repo="${BASH_REMATCH[2]}"
number="${BASH_REMATCH[3]}"
pr_url="https://github.com/${owner}/${repo}/pull/${number}"
repo_url="https://github.com/${owner}/${repo}"

# Works for PRs from forks too, since refs/pull/<n>/head lives on the base repo.
lookup_head_sha() {
  local remote sha
  for remote in "git@github.com:${owner}/${repo}.git" "${repo_url}.git"; do
    sha=$(GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="ssh -o BatchMode=yes" \
      git ls-remote "$remote" "refs/pull/${number}/head" 2>/dev/null | cut -f1) || true
    if [[ "$sha" =~ ^[0-9a-f]{40}$ ]]; then
      echo "$sha"
      return 0
    fi
  done
  return 1
}
head_sha=$(lookup_head_sha || true)

head_line="Always QA the PR's latest head, not whatever your workspace starts on. Follow step 3 to fetch and verify it, and follow step 6 to check it again right before posting: if it moved, re-run everything on the new head, and name only the SHA you ended on in the results comment."
if [[ -n "$head_sha" ]]; then
  head_line="The PR's head was ${head_sha} when this agent was launched, but new commits may land while you work. ${head_line}"
fi

skill_body=$(awk 'n >= 2 { print; next } /^---$/ { n++ }' "${SKILL_DIR}/SKILL.md")

requester="${QA_REQUESTED_BY:-$(git config user.name 2>/dev/null || true)}"
requester_login="${QA_REQUESTER_GITHUB:-$(git config github.user 2>/dev/null || true)}"
requester_login="${requester_login#@}"
if [[ -n "$requester_login" && ! "$requester_login" =~ ^[A-Za-z0-9-]+$ ]]; then
  echo "error: QA_REQUESTER_GITHUB must be a GitHub login, got '${requester_login}'" >&2
  exit 2
fi
requester_line=""
if [[ -n "$requester" && -n "$requester_login" ]]; then
  requester_line="This QA was requested by ${requester}, whose GitHub login is @${requester_login}."
elif [[ -n "$requester" ]]; then
  requester_line="This QA was requested by ${requester}."
elif [[ -n "$requester_login" ]]; then
  requester_line="This QA was requested by the GitHub user @${requester_login}."
fi

extra_line=""
if [[ -n "${QA_EXTRA_INSTRUCTIONS:-}" ]]; then
  extra_line="Additional instructions from the requester: ${QA_EXTRA_INSTRUCTIONS}"
fi

prompt=$(jq -rn \
  --arg prUrl "$pr_url" \
  --arg requesterLine "$requester_line" \
  --arg headLine "$head_line" \
  --arg extraLine "$extra_line" \
  --arg skill "$skill_body" \
  --rawfile overlay "${SKILL_DIR}/scripts/overlay.js" \
  --rawfile recorder "${SKILL_DIR}/scripts/recorder.mjs" \
  '"QA this pull request: \($prUrl)
\(if $requesterLine == "" then "" else "\n\($requesterLine)\n" end)
\($headLine)
\(if $extraLine == "" then "" else "\n\($extraLine)\n" end)
Follow the cloud-agent-pr-qa skill below. It is included inline because personal skills are not available in Cloud Agents. You are running in a Cloud Agent, so step 0 will find your agent ID. Never run launch-cloud-agent.sh.

The skill'"'"'s recorder scripts are included after the skill. In step 5, write each file to the path shown, with exactly the contents shown, instead of copying them from the skill'"'"'s directory.

<skill name=\"cloud-agent-pr-qa\">
\($skill)
</skill>

<file path=\"/tmp/qa-recorder/overlay.js\">
\($overlay)</file>

<file path=\"/tmp/qa-recorder/recorder.mjs\">
\($recorder)</file>
"')

if [[ "$print_prompt" == 1 ]]; then
  printf '%s\n' "$prompt"
  exit 0
fi

# The API's own default model can be invalid, so always send one. Without a model argument, use
# whichever model the API currently aliases as `opus-latest`.
if [[ -z "$model" ]]; then
  model=$(curl -sS --fail --config <(auth_config) "${API}/models" 2>/dev/null |
    jq -r 'first(.items[] | select((.aliases // []) | index("opus-latest")) | .id) // empty' 2>/dev/null) || true
  if [[ -z "$model" ]]; then
    model="claude-opus-5-5"
    echo "Couldn't look up the latest Claude Opus; using ${model}." >&2
  fi
fi

# The prompt and body go through stdin because they're too big for a command-line argument.
post_agent() {
  local repo_entry="$1"
  printf '%s' "$prompt" |
    jq -Rs \
      --arg model "$model" \
      --argjson repo "$repo_entry" \
      '{prompt: {text: .}, model: {id: $model}, repos: [$repo], autoCreatePR: false}' |
    curl -sS --fail-with-body -X POST "${API}/agents" \
      --config <(auth_config) \
      -H "Content-Type: application/json" \
      --data-binary @-
}

error_code() {
  jq -r '.error.code // empty' <<<"$1" 2>/dev/null || true
}

# An empty response means curl couldn't reach the API at all.
is_retryable() {
  [[ -z "$1" ]] || grep -qiE 'rate.limit|"isRetryable": *true|resource_exhausted|unavailable' <<<"$1"
}

# Sets `response`. Retries retryable errors with a short backoff, except PR lookup failures: those
# keep failing with the PR URL, so the caller falls back to startingRef instead.
launch() {
  local repo_entry="$1" delay=15 attempt
  for attempt in 1 2 3 4; do
    if response=$(post_agent "$repo_entry"); then
      return 0
    fi
    if [[ "$(error_code "$response")" == "pr_resolution_failed" ]] || ! is_retryable "$response"; then
      return 1
    fi
    if (( attempt == 4 )); then
      return 1
    fi
    echo "Rate limited by the Cursor API; retrying in ${delay}s..." >&2
    sleep "$delay"
    delay=$(( delay * 2 ))
  done
}

# Tries the PR URL, then the PR head commit. Returns 0 when the agent launched, 1 when a later
# round might succeed, and 2 when no amount of waiting will help.
launch_round() {
  launched_with="prUrl"
  if launch "$(jq -n --arg url "$repo_url" --arg prUrl "$pr_url" '{url: $url, prUrl: $prUrl}')"; then
    return 0
  fi
  if [[ "$(error_code "$response")" != "pr_resolution_failed" ]]; then
    is_retryable "$response" && return 1
    return 2
  fi
  if [[ -z "$head_sha" ]]; then
    head_sha=$(lookup_head_sha || true)
  fi
  if [[ -z "$head_sha" ]]; then
    echo "Cursor couldn't look up the PR, and git ls-remote couldn't find refs/pull/${number}/head to launch on instead." >&2
    is_retryable "$response" && return 1
    return 2
  fi
  echo "Cursor couldn't look up the PR ($(jq -r '.error.message // empty' <<<"$response")). Launching on the PR head commit ${head_sha} with startingRef instead." >&2
  launched_with="startingRef ${head_sha}"
  if launch "$(jq -n --arg url "$repo_url" --arg ref "$head_sha" '{url: $url, startingRef: $ref}')"; then
    return 0
  fi
  is_retryable "$response" && return 1
  return 2
}

fail_launch() {
  echo "error: failed to launch the Cloud Agent. API response:" >&2
  echo "$response" >&2
  exit "$1"
}

# GitHub's org-wide rate limits on Cursor often last several minutes, longer than the backoff in
# `launch`, so keep running whole rounds until one gets through.
max_wait="${QA_LAUNCH_MAX_WAIT:-600}"
round_delay=180
deadline=$(( SECONDS + max_wait ))
round=1
while true; do
  status=0
  launch_round || status=$?
  if (( status == 0 )); then
    break
  fi
  if (( status == 2 )); then
    fail_launch 1
  fi
  if (( SECONDS + round_delay > deadline )); then
    echo "error: still rate-limited after ${round} rounds over $(( SECONDS / 60 )) minutes." >&2
    fail_launch 4
  fi
  echo "Launch round ${round} hit a retryable error at $(date +%T); trying again in ${round_delay}s..." >&2
  sleep "$round_delay"
  round=$(( round + 1 ))
done

echo "$response" | jq --arg launchedWith "$launched_with" \
  '{id: (.agent.id // .id), url: (.agent.url // .url), launchedWith: $launchedWith}'
