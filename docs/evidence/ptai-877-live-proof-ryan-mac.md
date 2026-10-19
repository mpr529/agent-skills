# PTAI-877 live proof: Ryan's Mac, signed in to Claude Code

| Field | Value |
| --- | --- |
| Run at | `9a8ab76ff68895f9476d1c4136be1ab735ba0fa7`. This is not the head this file sits on. |
| Run by | Ryan Burgett, on his Mac, signed in to Claude Code (claude.ai, enterprise). |
| How the output got here | Ryan pasted it into a message. It was transcribed verbatim, with no paraphrase. The cloud agent did not re-run any of these blocks. |
| Proof tier for `9a8ab76` | **live-verified** for the signed-in Jira `ok` path, run by Ryan. Block 4 is truncated, so it proves nothing on its own. |
| Fix commit this sits on | `26d97a6`, the shebang restore. Gate commit `9ebf445`. |

## Block 1: head

```
$ git rev-parse HEAD
9a8ab76ff68895f9476d1c4136be1ab735ba0fa7 (fast-forward fdd181c..9a8ab76)
```

## Block 2: verify through Claude Code, no token override

```
$ unset CONNECT_MCP_TOKEN_JIRA
$ python3 scripts/connect.py verify --server jira; echo "exit=$?"
jira  ok  path: client-native  jira_get_current_user answered through Claude Code
exit=0
```

## Block 3: the raw stream of the same Claude call

```
Warning: claude.ai MCP servers blocked by enterprise policy: claude.ai Gem, claude.ai Google Slides, claude.ai Google Docs, claude.ai Google Sheets, claude.ai Lusha, claude.ai Smartsheet, claude.ai Workiva MCP Gateway (staging), claude.ai Gong MCP, claude.ai SalesForce, claude.ai Semrush, claude.ai Adobe for creativity, claude.ai ZoomInfo, claude.ai Workato Jira BT Dev, claude.ai GTM Assistant MCP Test, claude.ai SFDC connectortest, claude.ai monday.com, claude.ai Microsoft 365
claude exit=0
['system', 'system', 'system', 'assistant', 'rate_limit_event', 'system', 'user', 'assistant', 'result']
{'subtype': 'success', 'is_error': False, 'num_turns': 2, 'permission_denials': []}
```

## Block 4: the same server without the Claude Code path (TRUNCATED)

```
$ python3 scripts/connect.py verify --server jira --no-client; echo "exit=$?"
jira  needs-auth  path: none  401 from initialize: not signed in yet
needs-auth means sign in or re-authorize in your client, then run verify again. A 401 or 403 before sign-in is expected, not broken. So is a server that answers tools/list with no allowlisted read tool, because sign-in could
[PASTE TRUNCATED BY RYAN HERE; NO EXIT CODE RECORDED]
```

Block 4 was cut off in the paste, and no exit code was recorded. Nothing after the truncation point is recorded here, and no exit code is inferred. The line that did print, `jira  needs-auth  path: none  401 from initialize: not signed in yet`, is the expected control result for `--no-client` before sign-in.

## What Block 3 does and does not show

- The stream's event types, in order, are `system`, `system`, `system`, `assistant`, `rate_limit_event`, `system`, `user`, `assistant`, `result`. That order fits one tool round: an `assistant` turn that calls the tool, a `user` turn that carries its result, and a closing `assistant` text turn.
- The `result` event is `success`, `is_error` false, two turns, and no permission denials. That fits a completed run.
- **The paste does not show the contents of the `user` event.** It does not show whether that event carries the `jira_get_current_user` `tool_result`. I could not confirm that from the paste alone.
- Block 2 is a separate call with the same argv. Its `ok` verdict only comes from a matching, non-error `tool_result` in that call's stream. That is indirect support for the claim, not confirmation of Block 3's `user` event.
- The `Warning:` line appears above `claude exit=0`. The paste does not say whether it went to stdout or stderr. Verify skips non-JSON stdout lines, so it would not affect the parse either way.

## The shebang fix does not touch the verify path

The shebang fix is `26d97a6`, and the gate is `9ebf445`. Between `9a8ab76` and the new head, the diff is:

```
 .../agent-tooling/connect-mcp/scripts/connect.py        |  1 +
 tests/connect-mcp/connect_selftest.py                   | 17 +++++++++++++++++
 2 files changed, 18 insertions(+)
```

- The one change in `scripts/` is the shebang line, `+#!/usr/bin/env python3`, at line 1 of `connect.py`.
- No file mode changed. `git diff --summary` shows nothing.
- The test file change adds the `entrypoint-runs-directly` case. It is in `tests/`, not `scripts/`, and it does not run on the verify path.

Verify-path proof, by AST, comparing each definition at `9a8ab76` with the new head:

| Module | Verify-path definitions compared | Differing |
| --- | --- | --- |
| `connect.py` | 2 (`_cmd_verify`, `main`) | none |
| `verify_servers.py` | 4 | none |
| `mcp_http.py` | 12 | none |
| `claude_client.py` | 15 | none |
| `catalog.py` | 10 (the verify-used definitions) | none |
| `models.py` | 9 | none |
| `clients.py` | 3 (`CLIENTS`, `_read_mcp_servers`, `_json_object`) | none |

**55 of 55 identical.** Whole-file AST comparison is also equal for all seven modules, so no module-level code changed either. A Python comment, such as the shebang, does not appear in the AST, so this comparison ignores it. A shebang is not a verify behavior, and the direct-execution gate is what covers it.

One note. `connect.py` is the file that holds the verify entry point. It is on the verify path in that sense. The change is at line 1 only, outside every verify definition. I read the stop condition as "no verify logic changed", and that holds. If you read it as "no change to any file that contains verify", this is the one case to decide.

## Commit trailer

The commit `26d97a6` carries a `Co-authored-by: ryanburgett-wk` trailer in its message. I did not write that trailer. I left the commit as it is, and I did not amend it.

## Who ran what

- Blocks 1 to 4 were run by Ryan, on his Mac, at `9a8ab76`. The cloud agent transcribed them.
- The verify-path AST comparison, the file diff, and the per-file direct-execution check were run by the cloud agent on the cloud VM. Those are in `docs/evidence/ptai-877-entrypoint-check.md`.
