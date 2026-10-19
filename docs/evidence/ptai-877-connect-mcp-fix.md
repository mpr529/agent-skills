# PTAI-877 connect-mcp fix: before and after

This file records the fix for the three findings from the live proof in [ptai-877-live-proof.md](ptai-877-live-proof.md). The repo has no evidence gate, so nothing checks this file. It records one run.

| Field | Value |
| --- | --- |
| Parent code head (this file was written on top of it) | `97842620c2abd6f58d6909e354c59c3620cd56cc` (`9784262`, the verify commit) |
| Head the live proof ran at | `782e726df1110dfa3955aa5f6b1457b768ba6453` |
| Branch | `cursor/ptai-877-skill-pack-fix-7a6b`, pushed to `cursor/ptai-877-skill-pack-c5d3` (PR #209, draft) |
| Raw before output | [ptai-877-connect-mcp-fix-before.txt](ptai-877-connect-mcp-fix-before.txt) |
| Raw after output | [ptai-877-connect-mcp-fix-after.txt](ptai-877-connect-mcp-fix-after.txt) |
| Environment | Cloud VM, Python 3.12.3, Node 22.23.3, Claude Code 2.1.303 installed with npm into `~/.local/claude-cli`. Live runs used a scratch HOME. Ryan's real HOME was not touched. |
| `docs/evidence/README.md` | Not in this repo. This file follows the header format of the other evidence files here. |

## Commits

| Item | Commit | Change |
| --- | --- | --- |
| 3 (F2) | `da6c82f` | Apply removes its lock file after release, and only when the inode check passes. |
| 2 (F1) | `737def7` | `present` rows print `present`. Only rows apply added print `configured`. |
| 1 | `9784262` | Verify takes a `client-native` path through `claude -p`, the `env-token` override, or `none`. |

## Proof tier per item

| Item | Tier | Why |
| --- | --- | --- |
| 1, sign-in gap | **verifier-blocked** for the signed-in `ok` path | The code path is unit-test-verified with a fake client. The real `claude -p` call was run live on the VM and reached the not-signed-in branch. The signed-in branch needs a Claude Code sign-in and a Jira sign-in, and this VM has neither. Cursor has no verified path, so it is reported as `none`. |
| 2, F1 | **live-verified** (VM, scratch HOME) | The real script ran twice on a scratch HOME. Before: the second run printed `configured` for all 22 rows. After: it printed `present`. Selftests cover the literal lines. |
| 3, F2 | **live-verified** (VM, scratch HOME) | Before: `.claude.json.lock` and `.cursor/mcp.json.lock` remained after each run. After: no lock file remained. The race case is covered by selftests. |

Ryan's Mac has not been run. See the commands at the end.

## Selftest counts

| Run | python3 | python3 -O |
| --- | --- | --- |
| Before, baseline harness at `782e726` | 78 pass | 78 pass |
| Before, fixed-head harness on `782e726` code | 61 pass, 35 fail | 61 pass, 35 fail |
| After, fixed head `9784262` | 96 pass | 96 pass |

The before-run of the fixed-head harness is the evidence that each new case fails on the old code. The 35 failures include 17 new cases, `apply-twice-identical` and `apply-lock-held-refused`, which changed expectation, and the harness cases whose expected lines now carry `path:` or `present`.

## New cases, before and after

| Case | Item | Before (`782e726` code) | After |
| --- | --- | --- | --- |
| `apply-present-prints-present` | 2 | FAIL: printed `configured` for `jira` | pass |
| `apply-second-run-silent` | 2 | FAIL: first line `cursor  amplitude  configured` | pass |
| `apply-leaves-no-lock-file` | 3 | FAIL: `[['.claude.json.lock'], ['.claude.json.lock']]` | pass |
| `apply-lock-serializes-concurrent-applies` | 3 | pass (guard, see below) | pass |
| `apply-lock-race-bite` | 3 | FAIL: `'_lock_is_current'` (the seam is missing on the old code) | pass, prints `bite caught` |
| `verify-client-native-ok` | 1 | FAIL: no `ClaudeCode` on the old code | pass |
| `verify-client-native-through-main` | 1 | FAIL: `main()` takes no client argument | pass |
| `verify-client-native-401-needs-auth` | 1 | FAIL: no `ClaudeCode` | pass |
| `verify-client-native-tool-error-broken` | 1 | FAIL: no `ClaudeCode` | pass |
| `verify-client-native-not-logged-in-needs-auth` | 1 | FAIL: no `ClaudeCode` | pass |
| `verify-client-native-cli-failure-unreachable` | 1 | FAIL: no `ClaudeCode` | pass |
| `verify-client-native-no-call-needs-auth` | 1 | FAIL: no `ClaudeCode` | pass |
| `verify-client-native-wrong-args-needs-auth` | 1 | FAIL: no `ClaudeCode` | pass |
| `verify-client-native-run-error-unreachable` | 1 | FAIL: no `ClaudeCode` | pass |
| `verify-env-token-overrides-client` | 1 | FAIL: `main()` takes no client argument | pass |
| `verify-no-client-on-path-is-none` | 1 | FAIL: `main()` takes no client argument | pass |
| `verify-no-client-flag-is-none` | 1 | FAIL: `main()` takes no client argument | pass |
| `verify-client-native-needs-config-entry` | 1 | FAIL: `main()` takes no client argument | pass |

Honest notes on the before column:

- The Item 1 cases fail on the old code because the seam they call does not exist yet. They do not fail on a wrong `ok` or a wrong status. The old code could not produce a client-native verdict at all, so these are fail-by-missing-function, not fail-by-wrong-behavior.
- `apply-lock-serializes-concurrent-applies` passes on the old code. The old code never unlinks, so it cannot race. The case is a guard: it fails if a later change unlinks the file without the inode check. The bite case checks that the guard really catches the naive unlink.
- `apply-lock-race-bite` fails on the old code only because `_lock_is_current` does not exist there. On the fixed head it removes the inode check and runs the serialize case. That case fails with two holders inside the lock, and the bite passes.

Bite output on the fixed head:

```
bite caught: apply-lock-serializes-concurrent-applies fails without the inode check (got (2, ["[Errno 2] No such file or directory: '/tmp/.../.claude.json.lock'"]), want (1, []))
```

## Lock race, F2

The naive fix unlinks the lock file on release. A process still waiting on the old inode can then take the lock while a third process creates a new lock file and takes that one too. The fix stats the path after taking the flock and compares it with the open file. If they differ, the process closes the handle and retries. It unlinks only while holding the lock, and only when the same check passes.

## Scanner findings by line (fixed head)

`run_skill_scan.py --dirs skills/engineering/agent-tooling/connect-mcp` reports three findings. All are the known config-path matches, and no new finding appeared.

| Line on `9784262` | Line on `782e726` | Description |
| --- | --- | --- |
| `scripts/connect.py:201` | `scripts/connect.py:195` | `return f"~/{client.config_rel}"`, Sensitive directory access |
| `scripts/connect.py:207` | `scripts/connect.py:201` | `config_path = home / client.config_rel`, Sensitive directory access |
| `scripts/connect.py:274` | `scripts/connect.py:268` | `config = home / client.config_rel`, Sensitive directory access |

The lines moved only because new code was added above them.

## Other common checks

| Check | Before (`782e726`) | After (`9784262`) |
| --- | --- | --- |
| `connect.py validate` | pass | pass |
| CI unit loop, `tests/*/` | fails only on the new harness cases, as listed above | pass, 117 + 4 + 3 tests |
| Pack verifier | pass, 76 files | pass, 76 files |
| Quickstart gate | pass | pass, 8 checks, 7 rules |

The `pnpm` verifier (`pnpm test:pack`) was not run. It needs registry credentials on this VM. The plain Node verifier it wraps was run.

## What is not verified

- A signed-in `client-native` `ok`. It needs a Claude Code sign-in and a Jira sign-in, and this VM has neither. Ryan's Mac run is the first live check of that branch.
- That `claude -p` reads the Jira OAuth state held by Claude Code. The CLI help says `--bare` skips keychain reads, which suggests the default mode reads them. That is not proof for MCP OAuth. The Mac run tests it.
- Servers that a Claude Code plugin supplies. Verify reports them as `path: none`, because it reads only `~/.claude.json`.

## Cursor

Cursor desktop has no verified client-native path. The Cursor CLI (`agent`) has `agent -p` and `agent mcp login`, but `agent mcp list-tools` only lists tools and does not call one. Its MCP sign-in is its own `agent mcp login`, and the docs do not say it shares the desktop app's sign-in. `agent -p` is model-mediated. Without a safe way to call one read tool through the desktop sign-in, verify reports Cursor servers as `path: none`, and Cursor needs `CONNECT_MCP_TOKEN_<NAME>` for an `ok`.

## Commands for Ryan's Mac

No tokens appear here. Run these in a terminal on the Mac, in your real HOME. Nothing in them writes outside the Claude Code config.

```bash
# 1. Check out the fixed branch (read-only git steps)
cd /path/to/agent-skills
git fetch origin cursor/ptai-877-skill-pack-c5d3
git checkout cursor/ptai-877-skill-pack-c5d3
git rev-parse HEAD            # must print the new head SHA for PR #209

# 2. Confirm Claude Code is installed and signed in
claude --version
claude auth status            # look for "loggedIn": true

# 3. Make sure no token override is set, so verify takes the client path
unset CONNECT_MCP_TOKEN_JIRA

# 4. Apply in your real HOME. It is safe to run again.
cd skills/engineering/agent-tooling/connect-mcp
python3 scripts/connect.py apply
python3 scripts/connect.py apply     # second run: every line should say present

# 5. Sign in to Jira in Claude Code if you have not already:
#    run `claude`, type /mcp, select jira, choose Authenticate, then exit.

# 6. Verify one server through Claude Code
python3 scripts/connect.py verify --server jira
echo "exit=$?"

# 7. Control: the same server with the Claude Code path off. Expect path: none.
python3 scripts/connect.py verify --server jira --no-client
```

What the output means for step 6:

| Output | Meaning |
| --- | --- |
| `jira  ok  path: client-native  jira_get_current_user answered through Claude Code` and `exit=0` | Claude Code ran the one allowlisted read tool with `{}`, and it returned without error. That is the proof: the sign-in Claude Code holds answered. |
| `jira  needs-auth  path: client-native  ...` | Claude Code is not signed in, or Jira is not signed in there. The detail names which. Sign in as in step 5, then run step 6 again. |
| `jira  broken  path: client-native  jira_get_current_user returned an error through Claude Code: ...` | Jira answered with an error that is not a sign-in error. Send the detail line to the Jira owner. |
| `jira  unreachable  path: client-native  claude -p did not finish: ...` | The `claude -p` run failed or timed out. Run `claude -p "say ok"` to check the CLI. |
| `jira  ... path: none  ...` | The client path did not run. Either `claude` is not on PATH, or `~/.claude.json` has no `jira` entry with the URL from `servers.json`. Check with `python3 -c 'import json,os; print(json.load(open(os.path.expanduser("~/.claude.json")))["mcpServers"]["jira"]["url"])'`. |

Step 6 makes one short model call through `claude -p`. Verify without `--server` makes one such call for each server that has a read tool and is configured in `~/.claude.json`. That is up to six calls.

## Live runs in this file

- `live-apply` (both before and after) and `live-verify` are in the raw files. They used a scratch HOME at `/tmp/connect-live/before/home` and `/tmp/connect-live/after/home`.
- The real HOME of Ryan's Mac was not used. A fresh live run on his Mac is still needed after the fix.
