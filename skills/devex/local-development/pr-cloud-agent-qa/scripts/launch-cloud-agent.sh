#!/usr/bin/env bash
# Starts a Cursor Cloud Agent that QAs the given PR. The prompt carries this skill and the
# pr-browser-qa skill it uses, because personal skills aren't available in Cloud Agents.
# Usage: launch-cloud-agent.sh <pr-url> [model-id]
#        launch-cloud-agent.sh --list-models
#        launch-cloud-agent.sh --print-prompt <pr-url>
# Needs CURSOR_API_KEY (https://cursor.com/dashboard/api), curl and jq.
# The agent downloads both skills from Workiva/agent-skills at QA_SKILLS_REF (default master), so
# they always match. The prompt also carries this skill and the pr-browser-qa installed next to it
# (any other installed copy is ignored) as the fallback if that download fails.
# The requester named in the PR comment is `git config user.name`, or QA_REQUESTED_BY if set.
# The results comment @mentions QA_REQUESTER_GITHUB (a GitHub login), or `git config github.user`.
# QA_EXTRA_INSTRUCTIONS, if set, is added to the agent's prompt (e.g. setup hints from the requester).
# If Cursor can't look up the PR (it's often rate-limited), it launches on the PR's head commit instead.
# Rate limits are retried in rounds 3 minutes apart for up to QA_LAUNCH_MAX_WAIT seconds (default 2700).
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
# The API's own default model can be invalid, so always send one.
model="${2:-claude-opus-5-5}"

if [[ "$print_prompt" == 0 && -z "${CURSOR_API_KEY:-}" ]]; then
  echo "error: CURSOR_API_KEY is not set. Create a key at https://cursor.com/dashboard/api and export it." >&2
  exit 3
fi

if [[ "$pr_url" == "--list-models" ]]; then
  curl -sS --fail-with-body -H "Authorization: Bearer ${CURSOR_API_KEY}" "${API}/models"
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

skills_ref="${QA_SKILLS_REF:-master}"
if [[ ! "$skills_ref" =~ ^[A-Za-z0-9._/-]+$ ]]; then
  echo "error: QA_SKILLS_REF must be a branch, tag or commit of Workiva/agent-skills, got '${skills_ref}'" >&2
  exit 2
fi

# The two skills are released together, so only the copy installed alongside this one counts.
BASE_DIR=""
if [[ -f "${SKILL_DIR}/../pr-browser-qa/SKILL.md" ]]; then
  BASE_DIR="$(cd "${SKILL_DIR}/../pr-browser-qa" && pwd)"
else
  echo "warning: no pr-browser-qa next to this skill (${SKILL_DIR%/*}/pr-browser-qa), so the agent has no fallback if it can't download the skills from Workiva/agent-skills. Install the pr-cloud-agent-qa plugin to get both." >&2
fi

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

requester="${QA_REQUESTED_BY:-$(git config user.name 2>/dev/null || true)}"
requester_login="${QA_REQUESTER_GITHUB:-$(git config github.user 2>/dev/null || true)}"
requester_login="${requester_login#@}"
if [[ -n "$requester_login" && ! "$requester_login" =~ ^[A-Za-z0-9-]+$ ]]; then
  echo "error: QA_REQUESTER_GITHUB must be a GitHub login, got '${requester_login}'" >&2
  exit 2
fi

prompt_file=$(mktemp)
trap 'rm -f "$prompt_file"' EXIT

# Prints a file's contents inside a <file> block, under the path the agent should write it to.
file_block() {
  printf '<file path="%s">\n' "$2"
  cat "$1"
  printf '</file>\n\n'
}

{
  printf 'QA this pull request: %s\n\n' "$pr_url"
  if [[ -n "$requester" && -n "$requester_login" ]]; then
    printf 'This QA was requested by %s, whose GitHub login is @%s.\n\n' "$requester" "$requester_login"
  elif [[ -n "$requester" ]]; then
    printf 'This QA was requested by %s.\n\n' "$requester"
  elif [[ -n "$requester_login" ]]; then
    printf 'This QA was requested by the GitHub user @%s.\n\n' "$requester_login"
  fi
  if [[ -n "$head_sha" ]]; then
    printf "The PR's head was %s when this agent was launched, but new commits may land while you work. " "$head_sha"
  fi
  printf "Always QA the PR's latest head, not whatever your workspace starts on, and follow step 7 to check it again right before posting.\n\n"
  if [[ -n "${QA_EXTRA_INSTRUCTIONS:-}" ]]; then
    printf 'Additional instructions from the requester: %s\n\n' "$QA_EXTRA_INSTRUCTIONS"
  fi
  cat <<EOF
Follow the pr-cloud-agent-qa skill below. You're running in a Cloud Agent, so step 0 will find your agent id. Never run launch-cloud-agent.sh.

In step 1, download both skills from Workiva/agent-skills at ref ${skills_ref}, and follow those copies. The skill's references follow it, and then come the files of the pr-browser-qa installed with it, if any. They're the fallback pair, used only if that download fails.

<skill name="pr-cloud-agent-qa">
EOF
  awk 'n >= 2 { print; next } /^---$/ { n++ }' "${SKILL_DIR}/SKILL.md"
  printf '</skill>\n\n'
  file_block "${SKILL_DIR}/references/comments.md" "references/comments.md"
  # Cloud mode never uses the evals or the local-only files (the debug Chrome, session capture, and
  # the fixer), so they stay out of the prompt.
  if [[ -n "$BASE_DIR" ]]; then
    (cd "$BASE_DIR" && find . -type f -not -path './evals/*' -not -name '.*' \
      -not -name launch-debug-chrome.sh -not -name capture-session.mjs -not -name pr-browser-qa-fixer.md |
      sed 's|^\./||' | LC_ALL=C sort) |
      while IFS= read -r rel; do
        file_block "${BASE_DIR}/${rel}" "/tmp/pr-cloud-agent-qa/pr-browser-qa/${rel}"
      done
  fi
} > "$prompt_file"

if [[ "$print_prompt" == 1 ]]; then
  cat "$prompt_file"
  exit 0
fi

post_agent() {
  local repo_entry="$1" body
  body=$(jq -n \
    --rawfile prompt "$prompt_file" \
    --arg model "$model" \
    --argjson repo "$repo_entry" \
    '{prompt: {text: $prompt}, model: {id: $model}, repos: [$repo], autoCreatePR: false}')
  curl -sS --fail-with-body -X POST "${API}/agents" \
    -H "Authorization: Bearer ${CURSOR_API_KEY}" \
    -H "Content-Type: application/json" \
    --data-binary @- <<<"$body"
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
max_wait="${QA_LAUNCH_MAX_WAIT:-2700}"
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
