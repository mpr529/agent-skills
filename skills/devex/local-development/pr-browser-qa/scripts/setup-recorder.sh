#!/usr/bin/env bash
# Prepares the pr-browser-qa video recorder: installs a pinned Playwright library into a cache directory
# (once), copies this skill's recorder scripts next to it, and checks that a browser and ffmpeg
# are available. Prints the recorder directory on its last line.
#
# Usage: setup-recorder.sh [--into <dir>] [--narrate]
#   --into <dir>   Cloud mode: <dir> already has Playwright installed (node_modules/playwright), the
#                  one the tests use. Copy the recorder scripts there and install nothing, so testing
#                  and recording share one Playwright and one browser download.
#   --narrate      Also set up text-to-speech for narrated videos: Piper and its voice in <dir>/piper
#                  and <dir>/voices. If that fails, macOS `say` or espeak-ng is used instead. When no
#                  engine works it warns and carries on: the recorder then records without narration.
# Env:
#   PR_BROWSER_QA_RECORDER_DIR   install directory (default ~/.cache/pr-browser-qa-recorder)

set -euo pipefail

PLAYWRIGHT_VERSION="1.65.1"
PIPER_VERSION="1.3.0"
PIPER_VOICE="en_US-lessac-medium"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dir="${PR_BROWSER_QA_RECORDER_DIR:-$HOME/.cache/pr-browser-qa-recorder}"
existing=0
narrate=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --into) dir="${2:?--into needs a directory}"; existing=1; shift 2 ;;
    --narrate) narrate=1; shift ;;
    *) echo "usage: setup-recorder.sh [--into <dir>] [--narrate]" >&2; exit 2 ;;
  esac
done

command -v node >/dev/null || { echo "node isn't on PATH." >&2; exit 1; }
if [[ "$existing" == 1 ]]; then
  [[ -d "$dir/node_modules/playwright" ]] || { echo "$dir has no Playwright. Install it there first." >&2; exit 1; }
else
  mkdir -p "$dir"
fi

installed="$(cd "$dir" && node -p "require('playwright/package.json').version" 2>/dev/null || true)"
if [[ "$existing" == 0 && "$installed" != "$PLAYWRIGHT_VERSION" ]]; then
  cat > "$dir/package.json" <<EOF
{ "name": "pr-browser-qa-recorder", "private": true, "type": "module",
  "dependencies": { "playwright": "$PLAYWRIGHT_VERSION" } }
EOF
  (cd "$dir" && npm install --no-audit --no-fund --loglevel=error)
fi

cp "$here/recorder/recorder.mjs" "$here/recorder/overlay.js" "$here/recorder/capture-session.mjs" "$dir/"

# The recorder uses the installed Chrome (channel "chrome"). Fall back to Playwright's Chromium.
if ! (cd "$dir" && node -e "import('playwright').then(async ({ chromium }) => { const b = await chromium.launch({ channel: 'chrome' }); await b.close(); })" >/dev/null 2>&1); then
  if [[ "$existing" == 1 ]]; then
    # Cloud: the recorder falls back to the Chromium the tests already installed. Check it launches.
    (cd "$dir" && node -e "import('playwright').then(async ({ chromium }) => { const b = await chromium.launch(); await b.close(); })" >/dev/null 2>&1) || {
      echo "No browser launches headless from $dir's Playwright." >&2
      exit 1
    }
  else
    echo "Installed Chrome didn't launch headless; installing Playwright's Chromium." >&2
    (cd "$dir" && npx --yes "playwright@$PLAYWRIGHT_VERSION" install chromium)
  fi
fi

command -v ffmpeg >/dev/null || {
  echo "ffmpeg isn't on PATH. The recorder needs it to stack the caption strip under the app (brew install ffmpeg)." >&2
  exit 1
}

if [[ "$narrate" == 1 ]]; then
  piper_ok() { "$dir/piper/bin/python" -m piper --help >/dev/null 2>&1 && [[ -f "$dir/voices/$PIPER_VOICE.onnx" && -f "$dir/voices/$PIPER_VOICE.onnx.json" ]]; }
  if ! piper_ok; then
    echo "Setting up Piper text-to-speech for narration." >&2
    { python3 -m venv "$dir/piper" &&
      "$dir/piper/bin/pip" install --quiet --disable-pip-version-check "piper-tts==$PIPER_VERSION" &&
      "$dir/piper/bin/python" -m piper.download_voices --data-dir "$dir/voices" "$PIPER_VOICE"; } >&2 || true
  fi
  if piper_ok; then
    echo "Narration: Piper ($PIPER_VOICE)." >&2
  elif [[ "$(uname)" == Darwin ]] && command -v say >/dev/null; then
    echo "Narration: Piper couldn't be set up; using macOS say." >&2
  elif command -v espeak-ng >/dev/null; then
    echo "Narration: Piper couldn't be set up; using espeak-ng." >&2
  else
    echo "Narration unavailable: Piper couldn't be set up and neither macOS say nor espeak-ng is installed. Videos will be recorded without narration." >&2
  fi
fi
echo "$dir"
