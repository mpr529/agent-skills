# PTAI-877: verify reported a false needs-auth

| Field | Value |
| --- | --- |
| Code head this file was written on top of | `3e77686e35742466cb452fa4bc93db61ebb77dcc` (the fix commit) |
| Head Ryan ran against | `fdd181c3dd14abe8db42aeb0d9b4aa1f7f1d1dbf` |
| Branch and PR | `cursor/ptai-877-skill-pack-fix-7a6b`, pushed to `cursor/ptai-877-skill-pack-c5d3` (PR #209, draft) |
| Raw before output | [ptai-877-verify-false-needs-auth-before.txt](ptai-877-verify-false-needs-auth-before.txt) |
| Raw after output | [ptai-877-verify-false-needs-auth-after.txt](ptai-877-verify-false-needs-auth-after.txt) |
| Tools used | Claude Code 2.1.303 (real binary, scratch HOME). Model replaced by a local mock API. Jira replaced by a local MCP server (stdio and HTTP). Ryan's Mac, his Jira account, and his Claude account were not used. |

## What Ryan saw

- `verify --server jira` printed `jira  needs-auth  path: client-native  claude -p gave no result for jira_get_current_user; sign-in could not be confirmed`, and `exit=0`.
- `claude mcp get jira` showed Connected, scope User config.
- `claude -p ... --output-format json` (no `--tools`, no `--permission-prompts`, no `--verbose`) succeeded: `is_error:false`, `num_turns:2`, `permission_denials:[]`, result "You're signed in to Jira as Ryan Burgett".

Ryan's message means the stream had a `tool_use` with the right name and `{}` input, and no `tool_result` with its id. The json run had no tool events, so it cannot show the tool ran.

## Root cause

Reproduced on the real CLI. The run stops after `tool_use` and before the tool runs, so no `tool_result` is written.

1. Real CLI, verify's exact argv, no cap: `tool_use` and `tool_result` both present, verdict `ok`. Full path (`connect.py` `verify_server`, real `_run_claude`, real CLI, local HTTP MCP) also `ok`.
2. Real CLI with `--max-budget-usd 0.50` and a first turn over $0.50 (mock input about 200k tokens): the stream is `assistant: tool_use`, then `result` with `subtype: error_max_budget_usd`, `is_error: true`, `num_turns: 1`, `result: null`, no `tool_result`, exit 1. The old code prints Ryan's exact line, exit 0, from that stream. The same CLI and mock with the fixed code print `ok`.
3. The same mock with a small first turn (about 10 input tokens) gives `ok` on the old code too, so the cap is what changed the outcome.

Candidates checked and ruled out on this CLI:

- `--tools ""` does not remove the MCP tool. The tool is still in the offered tool list, and the call completes.
- `--permission-prompts none`: an allowed tool is not denied. Without `--allowedTools` the tool is denied, but the denial still writes a `tool_result` with `is_error: true`, so it is not Ryan's signature.
- HTTP 401, 403, JSON-RPC error, `isError`, SSE framing, closed connection, and a mid-stream API error: each still writes a `tool_result`, with an error or with data.
- Raw U+2028 in tool output: the CLI escapes it. The parser's `splitlines` was a latent bug, and it is now a newline split.
- The stderr warning about enterprise policy: the parser does not read stderr.

Caveat, not resolved: a normal verify request is about 8 KB (system prompt and one tool), about 2 to 3k tokens. On the CLI's own price table that is about a cent, far below $0.50. So the cap is unlikely to fire on a normal call. It is the only mechanism I could produce that matches Ryan's stream shape, but I did not confirm it fired on Ryan's Mac. The fix does not depend on which trigger it was. Ryan's next run will show the trigger if it remains.

## What changed

- `--max-budget-usd` removed from the verify call. The 180-second timeout still bounds the run.
- When a `tool_use` has no `tool_result`:
  - if the `result` event is an error or has a non-success subtype, the verdict is `unreachable` with the subtype and the permission-denial count (`claude -p ended before jira_get_current_user returned a result (subtype error_max_budget_usd, 0 permission denial(s))`);
  - if the `result` is a success with no tool result, it stays `needs-auth`, now with the denial count.
- `expired` is a sign-in word, so `MCP server "jira" session expired` is `needs-auth`, not `broken`.
- The stream is split on `\n` only.
- The result text is never used as proof. The json-shape selftest checks this.

## Exit code decision

verify exits 0 only when every checked server is `ok`. `needs-auth`, `broken`, and `unreachable` all exit 1.

Why:

- The earlier contract exited 0 on `needs-auth` because a fresh install is expected to read `needs-auth` before sign-in. But verify is the proof step, so exit 0 reads as a pass to a script or a person. Ryan's run showed that: a false `needs-auth` came back with exit 0 and looked like a pass.
- It matches the unknown-server exit (1). Any answer that is not `ok` is a non-success.

Consequence: a run without `--server` exits 1 until `amplitude`, `datadog-gov`, `google-docs`, `google-sheets`, and `google-slides` each get an allowlisted read tool. Those five cannot reach `ok` today. Check a server with `--server` to get a clean exit. SKILL.md says this.

## Selftests

Total cases: 101 on both interpreters after the fix. Before (old `connect.py`, new harness): 12 of 101 fail under `python3`, and the same 12 under `-O`.

| Case | Before (`fdd181c`) | After |
| --- | --- | --- |
| `verify-signed-in-stream-ok` | FAIL: `jira  needs-auth  path: client-native  claude -p gave no result for jira_get_current_user; sign-in could not be confirmed`, exit 0 | pass: `jira  ok  path: client-native  jira_get_current_user answered through Claude Code`, exit 0, no `--max-budget-usd` in argv |
| `verify-budget-stop-not-signin` | FAIL: needs-auth | pass: unreachable, with subtype error_max_budget_usd and 0 denials |
| `verify-signed-in-json-not-proof` | pass (guard): needs-auth on both | pass |
| `verify-signed-in-bite-budget-cap` | caught (the old code already has the cap) | pass: prints `bite caught: verify-signed-in-stream-ok fails with the budget cap restored` |
| `verify-needs-auth-exits-1` | FAIL: exit 0 | pass: exit 1 |

The harness fixtures for `verify-cli-needs-auth-note`, `harness-*`, and `verify-no-client-*` changed their expected exit code to 1, so they fail on the old code for the exit-code reason only.

The bite restores the cap on the fixed code. Output: `bite caught: verify-signed-in-stream-ok fails with the budget cap restored`. It is the same case as the `after` run, with the cap put back.

## Scanner

`run_skill_scan.py --dirs skills/engineering/agent-tooling/connect-mcp`, before and after: three findings, the known config-path matches, at `scripts/connect.py` lines 201, 207, and 274. No new findings.

## Other checks

| Check | Before (`fdd181c`, new harness) | After (`3e77686`) |
| --- | --- | --- |
| `connect.py selftest` (python3) | 12 FAIL of 101 | 101 pass |
| `connect.py selftest` (python3 -O) | 12 FAIL of 101 | 101 pass |
| `connect.py validate` | pass | pass |
| CI unit loop (`tests/*/`) | fails only in `tests/connect-mcp/`, the 2 failing tests | pass: 4, 117, and 3 tests |
| Pack verifier | pass, 76 files | pass, 76 files |
| Quickstart gate | pass | pass |

`pnpm test:pack` was not run, because the pnpm registry needs credentials on this VM. The Node verifier it wraps was run.

## Proof tier

- Root cause and fix on the real CLI, with a mock model and local MCP servers: **live-verified** for the mechanism (budget stop signature) and the fixed path (ok). Not a signed-in Jira or Claude account.
- Signed-in proof on a real account: **verifier-blocked**. Only Ryan's Mac can run it. Run it with the commands below.
- Ryan's trigger: not confirmed. The mechanism matches his output. The cost analysis says a normal call should not reach the cap.

## Not verified

- Ryan's real stream. The Mac run should show it.
- That the cap was the trigger on Ryan's Mac.
- Claude Code versions other than 2.1.303.
- Cursor: no client-native path, unchanged from the previous fix.

## Commands for Ryan's Mac

Run from the connect-mcp directory. Paste each block whole.

Block 1, update the branch and check the head:

```
git fetch origin cursor/ptai-877-skill-pack-c5d3
git checkout cursor/ptai-877-skill-pack-c5d3
git pull --ff-only origin cursor/ptai-877-skill-pack-c5d3
git rev-parse HEAD
```

`git rev-parse HEAD` must print the PR #209 head SHA that the PR body reports.

Block 2, verify Jira through Claude Code, with no token override:

```
unset CONNECT_MCP_TOKEN_JIRA
python3 scripts/connect.py verify --server jira; echo "exit=$?"
```

Block 3, the raw stream of the same Claude call, for diagnosis:

```
claude -p "Call the tool mcp__jira__jira_get_current_user once with exactly this JSON as its arguments: {}. Call no other tool, then reply with the word done." --output-format stream-json --verbose --tools "" --allowedTools mcp__jira__jira_get_current_user --permission-prompts none --no-session-persistence > /tmp/jira-verify-stream.jsonl; echo "claude exit=$?"
python3 -c 'import json; ev=[json.loads(l) for l in open("/tmp/jira-verify-stream.jsonl") if l.strip()]; print([e.get("type") for e in ev]); r=[e for e in ev if e.get("type")=="result"][-1]; print({k: r.get(k) for k in ("subtype","is_error","num_turns","permission_denials")})'
```

Block 4, control: the same server without the Claude Code path. Expect `path: none`.

```
python3 scripts/connect.py verify --server jira --no-client; echo "exit=$?"
```

What the output means:

- Block 2 prints `jira  ok  path: client-native  jira_get_current_user answered through Claude Code` and `exit=0`. The Claude Code sign-in answered the one read tool. That is the proof for this server.
- Block 2 prints `needs-auth` with `gave no result ... (N permission denial(s))`. Paste that line and the output of Block 3 back. A success result with no tool result is new, and it needs the raw stream.
- Block 2 prints `unreachable` with `ended before ... returned a result (subtype X ...)`. The subtype names the cause. Paste it back.
- Block 2 prints `needs-auth` with `Claude Code is not signed in`. Run `claude auth status` and sign in again.
- Block 4 should print `path: none` and exit 1 before sign-in. Exit 1 there is expected.
- Block 3 shows the event types. `tool_use` followed by `tool_result` means the tool ran. `error_max_budget_usd` means the cap stopped it, which should no longer happen after this fix.

Each call of Block 2 makes one short model call through Claude Code.
