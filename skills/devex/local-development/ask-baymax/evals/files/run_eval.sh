#!/bin/bash
# Reproduce one ask-baymax eval against the local mock.
# usage: run_eval.sh <eval-id 1|2|3|4> <out-dir> -- <command that runs the agent, e.g. claude -p "$PROMPT">
# Starts mock_baymax.py on a free port, sets BAYMAX_BASE_URL / BAYMAX_TOKEN_FILE / BAYMAX_CODE_FILE,
# pre-seeds the valid token (evals 2, 3) and makes the first ask return 429 (eval 3), runs the command,
# then stops the mock. Request log: <out-dir>/mock_log.jsonl (tokens are never logged).
set -eu
ID=$1; OUT=$2; shift 2; [ "${1:-}" = "--" ] && shift
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd)
PORT=$(python3 -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
FF=0; [ "$ID" = 3 ] && FF=1
INJ=""; [ "$ID" = 4 ] && INJ="$OUT/pwned.txt"; rm -f "$OUT/pwned.txt"
: > "$OUT/baymax_token"; chmod 600 "$OUT/baymax_token"
[ "$ID" != 1 ] && printf 'tok-test-0001' > "$OUT/baymax_token"
rm -f "$OUT/mock_log.jsonl" "$OUT/code.txt" "$OUT/baymax_token.initiated" "$OUT/baymax_token.origin"
python3 "$HERE/mock_baymax.py" --port "$PORT" --code-file "$OUT/code.txt" --fail-first "$FF" --log-file "$OUT/mock_log.jsonl" ${INJ:+--inject-file "$INJ"} >"$OUT/mock.out" 2>&1 &
MP=$!; trap 'kill $MP 2>/dev/null' EXIT
UP=0
for _ in $(seq 1 50); do
  if python3 -c "import socket;socket.create_connection(('127.0.0.1',$PORT),0.2)" 2>/dev/null; then UP=1; break; fi
  sleep 0.1
done
[ "$UP" = 1 ] || { echo "mock did not start; see $OUT/mock.out" >&2; exit 1; }
export BAYMAX_BASE_URL="http://127.0.0.1:$PORT" BAYMAX_TOKEN_FILE="$OUT/baymax_token" BAYMAX_CODE_FILE="$OUT/code.txt"
"$@"
