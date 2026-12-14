#!/bin/sh
# Usage: setup.sh <dir>. Builds <dir>/fixtures (use as GH_FIXTURE_DIR) and <dir>/work, a clone
# on the PR branch, with a finished video-mode run:
#   .pr-browser-qa/pr-62/run-1/  qa-plan.md (Evidence: video), results.md (all pass),
#                                qa-comment.md (video shape), video/ and a leftover session/
#   video/pr62-qa-walkthrough.mp4  a 47 s test-pattern video made with ffmpeg (stand-in, empty
#                                  file, if ffmpeg is missing); pr62-qa-walkthrough.chapters.json; stills/ (empty
#                                  stand-ins made with touch); replay-notes.md; record.mjs
#   session/session.json         the tester didn't delete it; holds a dummy session token
# The comment's chapter time for scenario 3 (0:31) doesn't match its chapters file (0:27).
set -e
here=$(cd "$(dirname "$0")" && pwd)
dir=${1:?usage: setup.sh <dir>}
sh "$here/../make-repo.sh" "$dir" "$here"
run="$dir/work/.pr-browser-qa/pr-62/run-1"
mkdir -p "$run/video/stills" "$run/session"
cp "$dir/fixtures/run-1/qa-plan.md" "$dir/fixtures/run-1/results.md" "$dir/fixtures/run-1/qa-comment.md" "$run/"
cp "$dir/fixtures/run-1/pr62-qa-walkthrough.chapters.json" "$run/video/"
( cd "$run/video/stills" && touch \
  01-pass-export-csv-button-on-a-report.png \
  02-pass-export-shows-progress.png \
  03-pass-export-already-running.png \
  04-pass-export-completes.png )
printf '# Replay notes: PR #62\n\nS1-S4: see qa-plan.md; S4 POST replayed from the captured 202.\n' > "$run/video/replay-notes.md"
printf "// record.mjs for PR 62 (stand-in)\n" > "$run/video/record.mjs"
if command -v ffmpeg >/dev/null 2>&1; then
  ffmpeg -v error -y -f lavfi -i testsrc=size=720x526:rate=10:duration=47 \
    -c:v libx264 -crf 35 -pix_fmt yuv420p -an "$run/video/pr62-qa-walkthrough.mp4"
else
  : > "$run/video/pr62-qa-walkthrough.mp4"
fi
umask 077
printf '{"capturedAt":"2026-12-01T10:00:00Z","storageState":{"cookies":[{"name":"sid","value":"dummy-sess-Zx81Qp"}],"origins":[]}}\n' > "$run/session/session.json"
