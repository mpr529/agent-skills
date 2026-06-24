#!/bin/bash
set -euo pipefail

# Fetches the latest quality.workiva.dev build artifact and extracts it.
# Prints the extraction directory path on success.
# Reuses an existing extraction if QUALITY_DOCS_DIR is already set and valid.

if [[ -n "${QUALITY_DOCS_DIR:-}" ]] && [[ -d "$QUALITY_DOCS_DIR/playwright" ]]; then
  echo "$QUALITY_DOCS_DIR"
  exit 0
fi

if ! gh auth status &>/dev/null; then
  echo "ERROR: gh CLI is not authenticated. Run 'gh auth login' first." >&2
  exit 1
fi

ARTIFACT_ID=$(gh api repos/Workiva/quality_docs/actions/artifacts \
  --jq '[.artifacts[] | select(.name=="github-pages" and .workflow_run.head_branch=="master")][0].id')

if [[ -z "$ARTIFACT_ID" || "$ARTIFACT_ID" == "null" ]]; then
  echo "ERROR: Could not find a github-pages artifact for Workiva/quality_docs." >&2
  exit 1
fi

EXTRACT_DIR=$(mktemp -d)
gh api "repos/Workiva/quality_docs/actions/artifacts/${ARTIFACT_ID}/zip" > "$EXTRACT_DIR/pages.zip"
(cd "$EXTRACT_DIR" && unzip -q pages.zip && tar xf artifact.tar -C .)

echo "$EXTRACT_DIR"
