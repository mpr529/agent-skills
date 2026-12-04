#!/usr/bin/env bash
# Prepares the pr-browser-qa video recorder: installs a pinned Playwright library into a cache directory
# (once), copies this skill's recorder scripts next to it, and checks that a browser and ffmpeg
# are available. Prints the recorder directory on its last line.
#
# Usage: setup-recorder.sh
# Env:
#   PR_BROWSER_QA_RECORDER_DIR   install directory (default ~/.cache/pr-browser-qa-recorder)

set -euo pipefail

PLAYWRIGHT_VERSION="1.65.1"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dir="${PR_BROWSER_QA_RECORDER_DIR:-$HOME/.cache/pr-browser-qa-recorder}"

command -v node >/dev/null || { echo "node isn't on PATH." >&2; exit 1; }
mkdir -p "$dir"

installed="$(cd "$dir" && node -p "require('playwright/package.json').version" 2>/dev/null || true)"
if [[ "$installed" != "$PLAYWRIGHT_VERSION" ]]; then
  cat > "$dir/package.json" <<EOF
{ "name": "pr-browser-qa-recorder", "private": true, "type": "module",
  "dependencies": { "playwright": "$PLAYWRIGHT_VERSION" } }
EOF
  (cd "$dir" && npm install --no-audit --no-fund --loglevel=error)
fi

cp "$here/recorder/recorder.mjs" "$here/recorder/overlay.js" "$here/recorder/capture-session.mjs" "$dir/"

# The recorder uses the installed Chrome (channel "chrome"). Fall back to Playwright's Chromium.
if ! (cd "$dir" && node -e "import('playwright').then(async ({ chromium }) => { const b = await chromium.launch({ channel: 'chrome' }); await b.close(); })" >/dev/null 2>&1); then
  echo "Installed Chrome didn't launch headless; installing Playwright's Chromium." >&2
  (cd "$dir" && npx --yes "playwright@$PLAYWRIGHT_VERSION" install chromium)
fi

command -v ffmpeg >/dev/null || {
  echo "ffmpeg isn't on PATH. The recorder needs it to stack the caption strip under the app (brew install ffmpeg)." >&2
  exit 1
}
echo "$dir"
