#!/usr/bin/env bash
# Example qa_script for the pr-qa `script` driver. Copy to qa/run.sh in your repo
# (base branch) and replace the checks. Contract: pr-qa SKILL.md, "Drivers".
# Side effects: none (writes only under $QA_OUT). Real scripts must list theirs
# here, since pr-qa quotes this header when it asks the user to approve a run.
set -euo pipefail
: "${QA_MODE:?}" "${QA_OUT:?}"

case "$QA_MODE" in
  list)
    # Runs before the user approves, with no secrets and no QA_SRC: plan only.
    cat >"$QA_OUT/plan.json" <<'JSON'
[
  {"id": "src-builds", "tag": "auto", "what": "PR head builds and unit tests pass"},
  {"id": "token-reaches-base-code", "tag": "auto", "what": "allowlisted token is visible to base-branch code only"},
  {"id": "docs-read-well", "tag": "human", "what": "README changes read correctly"}
]
JSON
    ;;
  run)
    : "${QA_SRC:?}"
    # Anything from the PR head runs with the secret removed (add one -u per name
    # in qa_script_env). Base-branch code below may use it.
    if (cd "$QA_SRC" && env -u MY_QA_TOKEN -- bash -c 'test -z "${MY_QA_TOKEN-}"'); then
      build=true
    else
      build=false
    fi
    if [ -n "${MY_QA_TOKEN-}" ]; then token=true; else token=false; fi
    cat >"$QA_OUT/results.json" <<JSON
[
  {"id": "src-builds", "tag": "auto", "passed": $build, "detail": "PR head ran without MY_QA_TOKEN"},
  {"id": "token-reaches-base-code", "tag": "auto", "passed": $token, "detail": "token present in script env"}
]
JSON
    [ "$build" = true ] && [ "$token" = true ] || exit 1
    ;;
  *) echo "unknown QA_MODE: $QA_MODE" >&2; exit 2 ;;
esac
