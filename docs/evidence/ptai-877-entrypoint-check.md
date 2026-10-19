# PTAI-877: every executable under scripts/, run directly

Run by the cloud agent on the cloud VM. The checks are not Ryan's Mac run. Ryan's live proof is in [ptai-877-live-proof-ryan-mac.md](ptai-877-live-proof-ryan-mac.md).

| Field | Value |
| --- | --- |
| Before | `9a8ab76ff68895f9476d1c4136be1ab735ba0fa7` |
| Fix | `26d97a6` restores the shebang. `9ebf445` adds the gate. |

## Per-file result, each file run by its own path

Method: `stat` the mode, read line 1, then for executables run `./<file> validate` and record the exit code. Non-executables cannot be run by path, so the check records the refusal, then imports the module with `python3`.

Before, at `9a8ab76`:

```
catalog.py         mode=644 first-line="""Loads and validates servers.json and the read-only allowlist.""" direct: not executable (./catalog.py: Permission denied)
claude_client.py   mode=644 first-line="""Runs the one allowlisted read tool through Claude Code and classifies its stream-json result.""" direct: not executable (./claude_client.py: Permission denied)
clients.py         mode=644 first-line="""Detects MCP-capable clients, plans each server entry for each client, and applies the additions.""" direct: not executable (./clients.py: Permission denied)
config_file.py     mode=644 first-line="""Writes a client's MCP config safely: a sibling lock, an atomic replace, and a refusal when the file changed.""" direct: not executable (./config_file.py: Permission denied)
connect.py         mode=755 first-line="""Validate and classify MCP server entries in servers.json. direct: exit=2
                     output: ./connect.py: line 11: Validate and classify MCP server entries in servers.json.
mcp_http.py        mode=644 first-line="""Speaks the MCP streamable-HTTP handshake and calls the one allowlisted read tool.""" direct: not executable (./mcp_http.py: Permission denied)
models.py          mode=644 first-line="""Shared types for connect-mcp: verdict, status, transport, and the catalog and refusal errors.""" direct: not executable (./models.py: Permission denied)
reconcile.py       mode=644 first-line="""Compares the shipped catalog with the committed snapshot and reports drift.""" direct: not executable (./reconcile.py: Permission denied)
verify_servers.py  mode=644 first-line="""Verifies each hosted server by the path it can use: an env token, Claude Code, or no sign-in path.""" direct: not executable (./verify_servers.py: Permission denied)
```

After, at `9ebf445` (the fix and the gate):

```
catalog.py         mode=644 first-line="""Loads and validates servers.json and the read-only allowlist.""" direct: not executable (./catalog.py: Permission denied)
claude_client.py   mode=644 first-line="""Runs the one allowlisted read tool through Claude Code and classifies its stream-json result.""" direct: not executable (./claude_client.py: Permission denied)
clients.py         mode=644 first-line="""Detects MCP-capable clients, plans each server entry for each client, and applies the additions.""" direct: not executable (./clients.py: Permission denied)
config_file.py     mode=644 first-line="""Writes a client's MCP config safely: a sibling lock, an atomic replace, and a refusal when the file changed.""" direct: not executable (./config_file.py: Permission denied)
connect.py         mode=755 first-line=#!/usr/bin/env python3         direct: exit=0
                     output: ok: 11 servers (11 hosted, 0 local), 3 routes
mcp_http.py        mode=644 first-line="""Speaks the MCP streamable-HTTP handshake and calls the one allowlisted read tool.""" direct: not executable (./mcp_http.py: Permission denied)
models.py          mode=644 first-line="""Shared types for connect-mcp: verdict, status, transport, and the catalog and refusal errors.""" direct: not executable (./models.py: Permission denied)
reconcile.py       mode=644 first-line="""Compares the shipped catalog with the committed snapshot and reports drift.""" direct: not executable (./reconcile.py: Permission denied)
verify_servers.py  mode=644 first-line="""Verifies each hosted server by the path it can use: an env token, Claude Code, or no sign-in path.""" direct: not executable (./verify_servers.py: Permission denied)
```

Import check of the eight non-executable modules, at the fix: `models`, `config_file`, `clients`, `catalog`, `mcp_http`, `claude_client`, `verify_servers`, `reconcile`. Each prints `import ok`.

## Result

- Only `connect.py` is executable under `scripts/`. It is the only file the shebang fix applies to.
- It fails at `9a8ab76` and passes at the fix.
- The other eight are mode `644` modules imported by `connect.py`. They are not entry points, and they should not be executable. Their direct-run "Permission denied" is the expected result, not a defect. They import cleanly.

## The gate

`entrypoint-runs-directly` runs each executable under `scripts/` by its path with `validate`. It asserts exit 0 with the `ok:` line, then asserts the file starts with `#!/usr/bin/env python3`.

On `9a8ab76` (gate file copied in, production unchanged), `python3` and `python3 -O` each print:

```
FAIL entrypoint-runs-directly: got ('oserror', "[Errno 8] Exec format error: '/tmp/wt-934/skills/engineering/agent-tooling/connect-mcp/scripts/connect.py'"), want (0, 'ok:')
```

The run ends with `selftest` exit 1, and the failure is the only one.

At the fix, `python3` and `python3 -O` each print `selftest: ok (124 cases)`, with exit 0.

## Mechanics confirmed

Running `scripts/connect.py` directly is different from `python3 scripts/connect.py`. Directly, the kernel reads line 1 as the interpreter. Without a shebang, it hands the Python source to `/bin/sh`. That gives `Exec format error` from `execve`, or shell syntax errors on the first import line. The `python3 scripts/connect.py` form never reads line 1, so Ryan's blocks were unaffected by the bug.
