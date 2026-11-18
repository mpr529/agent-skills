#!/usr/bin/env bash
# Launch Chrome with a remote debugging (CDP) port and an isolated profile, so
# Playwright MCP (--cdp-endpoint) and Chrome DevTools MCP (--browser-url) can
# both attach to the same browser the user signs in to.
#
# Usage: launch-debug-chrome.sh [start-url]
# Env:
#   PR_BROWSER_QA_CDP_PORT      debugging port (default 9222)
#   PR_BROWSER_QA_PROFILE_DIR   user data dir (default ~/.pr-browser-qa-chrome-profile)
#   PR_BROWSER_QA_CHROME        path to a Chrome/Chromium binary (default: auto-detect)
#
# Exits 0 and prints the endpoint if a browser is already listening on the port.

set -euo pipefail

port="${PR_BROWSER_QA_CDP_PORT:-9222}"
profile="${PR_BROWSER_QA_PROFILE_DIR:-$HOME/.pr-browser-qa-chrome-profile}"
endpoint="http://127.0.0.1:${port}"
start_url="${1:-about:blank}"

if curl -fsS --max-time 2 "${endpoint}/json/version" >/dev/null 2>&1; then
  echo "Already running: a browser is listening at ${endpoint}"
  exit 0
fi

find_chrome() {
  if [[ -n "${PR_BROWSER_QA_CHROME:-}" ]]; then
    echo "$PR_BROWSER_QA_CHROME"
    return
  fi
  local candidates=(
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    "$HOME/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    "/Applications/Chromium.app/Contents/MacOS/Chromium"
  )
  for c in "${candidates[@]}"; do
    [[ -x "$c" ]] && { echo "$c"; return; }
  done
  for c in google-chrome google-chrome-stable chromium chromium-browser; do
    command -v "$c" >/dev/null 2>&1 && { command -v "$c"; return; }
  done
  return 1
}

chrome="$(find_chrome)" || {
  echo "Couldn't find Chrome or Chromium. Set PR_BROWSER_QA_CHROME to its binary path." >&2
  exit 1
}

mkdir -p "$profile"
nohup "$chrome" \
  --remote-debugging-port="$port" \
  --remote-debugging-address=127.0.0.1 \
  --user-data-dir="$profile" \
  --no-first-run \
  --no-default-browser-check \
  "$start_url" >/dev/null 2>&1 &

for _ in $(seq 1 30); do
  if curl -fsS --max-time 2 "${endpoint}/json/version" >/dev/null 2>&1; then
    echo "Launched: ${endpoint} (profile ${profile})"
    exit 0
  fi
  sleep 1
done

echo "Chrome started but ${endpoint} didn't respond within 30s." >&2
exit 1
