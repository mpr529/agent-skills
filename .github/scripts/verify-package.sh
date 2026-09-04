#!/usr/bin/env bash
# Verifies pnpm pack excludes development-only paths from published artifacts.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

DRY_RUN="$(pnpm pack --dry-run 2>&1)"

FORBIDDEN_PATTERNS=(
  '/evals/'
  '-workspace/'
  '/__pycache__/'
)

FAILED=0
for pattern in "${FORBIDDEN_PATTERNS[@]}"; do
  MATCHES="$(printf '%s\n' "$DRY_RUN" | rg "$pattern" || true)"
  if [[ -n "$MATCHES" ]]; then
    echo "ERROR: Published package must not include paths matching '${pattern}':"
    printf '%s\n' "$MATCHES"
    FAILED=1
  fi
done

REQUIRED_PATHS=(
  'marketplace.yaml'
  'skills/'
)

for required in "${REQUIRED_PATHS[@]}"; do
  if ! printf '%s\n' "$DRY_RUN" | rg -q "$required"; then
    echo "ERROR: Published package is missing required path: ${required}"
    FAILED=1
  fi
done

if [[ "$FAILED" -ne 0 ]]; then
  exit 1
fi

echo "Package contents verified: eval and workspace artifacts excluded."
