# PTAI-877 connect-mcp live proof

This file is a record of one live run of the connect-mcp skill. The repo has no evidence gate, so nothing checks this file. It documents the run and does not enforce anything.

| Field | Value |
| --- | --- |
| Head SHA recorded at | `0528ede1767604f986e90b45645ccb10487aeeca` (PR #209 head, checked before any step ran) |
| Branch | `cursor/ptai-877-skill-pack-c5d3`, PR #209 (draft) |
| Proof tier | **verifier-blocked** |
| Scratch HOME | `/tmp/connect-mcp-home.NFts6e`. Every live step ran with `HOME` set to this path. Its contents are not reproduced here. |
| Claude Code | 2.1.303 (`@anthropic-ai/claude-code`). Installed with `npm install --prefix ~/.local/claude-cli`, because the global npm prefix is not writable. |
| Cursor | Desktop app not installed on this VM and not run. The Cursor check is file-based: the script writes `~/.cursor/mcp.json` in the scratch HOME, and that is all it covers. |
| Recording | `ptai-877-live-proof.mp4`, a cloud-agent artifact. It is not committed to git. It was rendered from the real asciinema capture of the run. |

## Proof tiers

- `live-verified`: the step ran against the real target and gave the expected result.
- `verifier-blocked`: the step could not give its required result live. The blocker is named.
- `verifier-failed`: the step ran live and the result was a failure.

## Result

Overall tier: **verifier-blocked**.

- Live and as expected: detect, plan, apply, reconcile, a second apply that changes no file, the unknown-server negative control, the Claude Code client listing, and the Cursor file check.
- Blocked: `verify` reaching `ok` against a live hosted server. Every hosted server answered live and returned `needs-auth`. No sign-in token exists on this VM, so no server was checked as signed in.
- `verify` exits 0 when every result is `needs-auth`. That is by design: only `broken` and `unreachable` exit 1.

## Step index

| Step | Live or blocked | Exit code | Note |
| --- | --- | --- | --- |
| `00-preflight` | live | 0 | Head SHA and client version recorded before any step ran |
| `01-detect-as-is` | live | 0 | Cursor not found: no Cursor app-data directory in the scratch HOME and no `cursor` on PATH |
| `02-seed-cursor-appdir` | precondition seed, not a skill step | 0 | Creates the empty Cursor app-data directory in the scratch HOME so detect can see Cursor. The desktop app did not run. |
| `03-detect-after-seed` | live | 0 | Cursor found, but only from the seeded app-data directory |
| `04-plan-both` | live | 0 | Plan for both clients; writes nothing |
| `05-apply-first` | live | 0 | Writes `add` rows to `~/.cursor/mcp.json` and `~/.claude.json` in the scratch HOME |
| `06-verify-live` | blocked for the `ok` check; live answers recorded | 0 | Every hosted server answered live, all as `needs-auth`. No `ok`: no sign-in token exists on this VM. |
| `07-reconcile` | live | 0 | Compares shipped data with the committed snapshot. No network. |
| `08-fingerprint-before-second-apply` | live | 0 | SHA-256 of every file in the scratch HOME |
| `09-apply-second` | live | 0 | Second apply; writes nothing. See finding F1 on its output wording. |
| `10-fingerprint-after-second-apply` | live | 0 | SHA-256 of every file after the second apply |
| `11-no-change-diff` | live | 0 | Fingerprints from step 08 and step 10 are identical |
| `12-negative-control-unknown-server` | live | 1 | Negative control: unknown server name |
| `13-claude-mcp-list` | live | 0 | Claude Code client confirmation, reading the scratch HOME |
| `14-cursor-mcp-json` | file-based | 0 | Cursor check: the written file, not the desktop app |

## Steps, verbatim

### `00-preflight`: live

Head SHA and client version recorded before any step ran

Command:

```text
git -C /workspace rev-parse HEAD && git -C /workspace status --short && echo clean-check-done && claude --version
```

Output, verbatim:

```text
0528ede1767604f986e90b45645ccb10487aeeca
clean-check-done
2.1.303 (Claude Code)
```

Exit code: `0`

### `01-detect-as-is`: live

Cursor not found: no Cursor app-data directory in the scratch HOME and no `cursor` on PATH

Command:

```text
HOME=/tmp/connect-mcp-home.NFts6e python3 scripts/connect.py detect
```

Output, verbatim:

```text
Cursor desktop: not found
Claude Code: found (claude on PATH)
```

Exit code: `0`

### `02-seed-cursor-appdir`: precondition seed, not a skill step

Creates the empty Cursor app-data directory in the scratch HOME so detect can see Cursor. The desktop app did not run.

Command:

```text
mkdir -p /tmp/connect-mcp-home.NFts6e/.config/Cursor && echo seeded-app-data-dir
```

Output, verbatim:

```text
seeded-app-data-dir
```

Exit code: `0`

### `03-detect-after-seed`: live

Cursor found, but only from the seeded app-data directory

Command:

```text
HOME=/tmp/connect-mcp-home.NFts6e python3 scripts/connect.py detect
```

Output, verbatim:

```text
Cursor desktop: found (~/.config/Cursor)
Claude Code: found (claude on PATH)
```

Exit code: `0`

### `04-plan-both`: live

Plan for both clients; writes nothing

Command:

```text
HOME=/tmp/connect-mcp-home.NFts6e python3 scripts/connect.py plan
```

Output, verbatim:

```text
Cursor desktop: found (~/.config/Cursor)
Claude Code: found (claude on PATH)
cursor  amplitude  add
cursor  confluence  add
cursor  datadog  add
cursor  datadog-gov  add
cursor  gmail  add
cursor  google-calendar  add
cursor  google-docs  add
cursor  google-drive  add
cursor  google-sheets  add
cursor  google-slides  add
cursor  jira  add
claude-code  amplitude  add
claude-code  confluence  add
claude-code  datadog  add
claude-code  datadog-gov  add
claude-code  gmail  add
claude-code  google-calendar  add
claude-code  google-docs  add
claude-code  google-drive  add
claude-code  google-sheets  add
claude-code  google-slides  add
claude-code  jira  add
```

Exit code: `0`

### `05-apply-first`: live

Writes `add` rows to `~/.cursor/mcp.json` and `~/.claude.json` in the scratch HOME

Command:

```text
HOME=/tmp/connect-mcp-home.NFts6e python3 scripts/connect.py apply
```

Output, verbatim:

```text
cursor  amplitude  configured
cursor  confluence  configured
cursor  datadog  configured
cursor  datadog-gov  configured
cursor  gmail  configured
cursor  google-calendar  configured
cursor  google-docs  configured
cursor  google-drive  configured
cursor  google-sheets  configured
cursor  google-slides  configured
cursor  jira  configured
claude-code  amplitude  configured
claude-code  confluence  configured
claude-code  datadog  configured
claude-code  datadog-gov  configured
claude-code  gmail  configured
claude-code  google-calendar  configured
claude-code  google-docs  configured
claude-code  google-drive  configured
claude-code  google-sheets  configured
claude-code  google-slides  configured
claude-code  jira  configured
```

Exit code: `0`

### `06-verify-live`: blocked for the `ok` check; live answers recorded

Every hosted server answered live, all as `needs-auth`. No `ok`: no sign-in token exists on this VM.

Command:

```text
HOME=/tmp/connect-mcp-home.NFts6e python3 scripts/connect.py verify
```

Output, verbatim:

```text
amplitude  needs-auth  401 from initialize: not signed in yet
confluence  needs-auth  401 from initialize: not signed in yet
datadog  needs-auth  401 from initialize: not signed in yet
datadog-gov  needs-auth  401 from initialize: not signed in yet
gmail  needs-auth  401 from list_labels: not signed in yet
google-calendar  needs-auth  401 from list_calendars: not signed in yet
google-docs  needs-auth  tools/list answered (2 tools) but sign-in could not be confirmed; no allowlisted read tool yet
google-drive  needs-auth  401 from list_recent_files: not signed in yet
google-sheets  needs-auth  tools/list answered (6 tools) but sign-in could not be confirmed; no allowlisted read tool yet
google-slides  needs-auth  tools/list answered (4 tools) but sign-in could not be confirmed; no allowlisted read tool yet
jira  needs-auth  401 from initialize: not signed in yet
needs-auth means sign in or re-authorize in your client, then run verify again. A 401 or 403 before sign-in is expected, not broken. So is a server that answers tools/list with no allowlisted read tool, because sign-in could not be confirmed there.
```

Exit code: `0`

### `07-reconcile`: live

Compares shipped data with the committed snapshot. No network.

Command:

```text
python3 scripts/connect.py reconcile
```

Output, verbatim:

```text
{
  "schema": 1,
  "drift": []
}
```

Exit code: `0`

### `08-fingerprint-before-second-apply`: live

SHA-256 of every file in the scratch HOME

Command:

```text
find /tmp/connect-mcp-home.NFts6e -type f -exec sha256sum {} + | sort
```

Output, verbatim:

```text
dc9277846dc15c14315326dd58ee49dc527fbfc345b9f14bcf65d4b311044e3b  /tmp/connect-mcp-home.NFts6e/.claude.json
dc9277846dc15c14315326dd58ee49dc527fbfc345b9f14bcf65d4b311044e3b  /tmp/connect-mcp-home.NFts6e/.cursor/mcp.json
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  /tmp/connect-mcp-home.NFts6e/.claude.json.lock
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  /tmp/connect-mcp-home.NFts6e/.cursor/mcp.json.lock
```

Exit code: `0`

### `09-apply-second`: live

Second apply; writes nothing. See finding F1 on its output wording.

Command:

```text
HOME=/tmp/connect-mcp-home.NFts6e python3 scripts/connect.py apply
```

Output, verbatim:

```text
cursor  amplitude  configured
cursor  confluence  configured
cursor  datadog  configured
cursor  datadog-gov  configured
cursor  gmail  configured
cursor  google-calendar  configured
cursor  google-docs  configured
cursor  google-drive  configured
cursor  google-sheets  configured
cursor  google-slides  configured
cursor  jira  configured
claude-code  amplitude  configured
claude-code  confluence  configured
claude-code  datadog  configured
claude-code  datadog-gov  configured
claude-code  gmail  configured
claude-code  google-calendar  configured
claude-code  google-docs  configured
claude-code  google-drive  configured
claude-code  google-sheets  configured
claude-code  google-slides  configured
claude-code  jira  configured
```

Exit code: `0`

### `10-fingerprint-after-second-apply`: live

SHA-256 of every file after the second apply

Command:

```text
find /tmp/connect-mcp-home.NFts6e -type f -exec sha256sum {} + | sort
```

Output, verbatim:

```text
dc9277846dc15c14315326dd58ee49dc527fbfc345b9f14bcf65d4b311044e3b  /tmp/connect-mcp-home.NFts6e/.claude.json
dc9277846dc15c14315326dd58ee49dc527fbfc345b9f14bcf65d4b311044e3b  /tmp/connect-mcp-home.NFts6e/.cursor/mcp.json
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  /tmp/connect-mcp-home.NFts6e/.claude.json.lock
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  /tmp/connect-mcp-home.NFts6e/.cursor/mcp.json.lock
```

Exit code: `0`

### `11-no-change-diff`: live

Fingerprints from step 08 and step 10 are identical

Command:

```text
diff /tmp/live-proof/steps/08-fingerprint-before-second-apply.out /tmp/live-proof/steps/10-fingerprint-after-second-apply.out && echo no-file-changed
```

Output, verbatim:

```text
no-file-changed
```

Exit code: `0`

### `12-negative-control-unknown-server`: live

Negative control: unknown server name

Command:

```text
python3 scripts/connect.py verify --server no-such-server
```

Output, verbatim:

```text
error: no hosted server named "no-such-server" in servers.json
```

Exit code: `1`

### `13-claude-mcp-list`: live

Claude Code client confirmation, reading the scratch HOME

Command:

```text
HOME=/tmp/connect-mcp-home.NFts6e claude mcp list
```

Output, verbatim:

```text
Checking MCP server health…

amplitude: https://mcp.amplitude.com/mcp (HTTP) - ! Needs authentication
confluence: https://app.wdesk.com/s/mcp-proxy/confluence/mcp (HTTP) - ! Needs authentication
datadog: https://app.wdesk.com/s/mcp-proxy/datadog/mcp (HTTP) - ! Needs authentication
datadog-gov: https://app.wdesk.com/s/mcp-proxy/datadog-gov/mcp (HTTP) - ! Needs authentication
gmail: https://gmailmcp.googleapis.com/mcp/v1 (HTTP) - ✔ Connected
google-calendar: https://calendarmcp.googleapis.com/mcp/v1 (HTTP) - ✔ Connected
google-docs: https://docsmcp.googleapis.com/mcp/v1 (HTTP) - ✔ Connected
google-drive: https://drivemcp.googleapis.com/mcp/v1 (HTTP) - ✔ Connected
google-sheets: https://sheetsmcp.googleapis.com/mcp/v1 (HTTP) - ✔ Connected
google-slides: https://slidesmcp.googleapis.com/mcp/v1 (HTTP) - ✔ Connected
jira: https://app.wdesk.com/s/mcp-proxy/jira/mcp (HTTP) - ! Needs authentication
```

Exit code: `0`

### `14-cursor-mcp-json`: file-based

Cursor check: the written file, not the desktop app

Command:

```text
cat /tmp/connect-mcp-home.NFts6e/.cursor/mcp.json
```

Output, verbatim:

```text
{
  "mcpServers": {
    "amplitude": {
      "type": "http",
      "url": "https://mcp.amplitude.com/mcp"
    },
    "confluence": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/confluence/mcp"
    },
    "datadog": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog/mcp"
    },
    "datadog-gov": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/datadog-gov/mcp"
    },
    "gmail": {
      "type": "http",
      "url": "https://gmailmcp.googleapis.com/mcp/v1"
    },
    "google-calendar": {
      "type": "http",
      "url": "https://calendarmcp.googleapis.com/mcp/v1"
    },
    "google-docs": {
      "type": "http",
      "url": "https://docsmcp.googleapis.com/mcp/v1"
    },
    "google-drive": {
      "type": "http",
      "url": "https://drivemcp.googleapis.com/mcp/v1"
    },
    "google-sheets": {
      "type": "http",
      "url": "https://sheetsmcp.googleapis.com/mcp/v1"
    },
    "google-slides": {
      "type": "http",
      "url": "https://slidesmcp.googleapis.com/mcp/v1"
    },
    "jira": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/jira/mcp"
    }
  }
}
```

Exit code: `0`

## Findings

Both findings are real and were not fixed. Each one reproduces from the steps above, and each is a candidate for a follow-up change. Neither blocks the connect flow.

**F1. Second `apply` says `configured` for rows it did not write** (minor, wording).
Step `09-apply-second` prints `configured` for all 22 rows. Step `05-apply-first` printed the same words, but on the first run those rows were `add` and were written. On the second run all 22 are `present` and nothing is written. The cause is `_apply_line` in `scripts/connect.py`, which maps both `add` and `present` to `configured`. `SKILL.md` describes `present` as "the client already has this URL". Expected: `present` or `unchanged` for those rows. Repro: steps `05` and `09`, or run `apply` twice on any home that has a Cursor or Claude Code config.

**F2. `apply` leaves empty `.lock` files behind** (minor, leftover files).
Step `08` shows `~/.cursor/mcp.json.lock` and `~/.claude.json.lock` after the first apply. On any system where `fcntl` is available, `_config_lock` opens the lock file and never removes it. Only the no-`fcntl` branch unlinks it. Repro: steps `05` and `08`, then `ls -a` the scratch HOME and its `.cursor` folder.

Observations, not bugs:

- `claude mcp list` (step `13`) shows the six Google servers as `Connected`, but `verify` (step `06`) returns `needs-auth` for all six. Claude Code's health check proves the connection. It does not prove sign-in. `verify` calls an allowlisted read tool, so it is the stricter check, and that difference is correct behavior.
- Cursor desktop's `"type": "http"` entry shape (step `14`) is still unconfirmed in the desktop app. This run confirms only that the file has that shape.
- The Claude Code CLI read the written `~/.claude.json` entries correctly (step `13` lists all 11 servers from them). That is a real client confirmation for Claude Code only.

## Blockers, named

- **B1, `verify` `ok` check (steps `06`).** No `CONNECT_MCP_TOKEN_*` variable is set on this VM, and no sign-in is possible here. Each server returned the following answer:
  - `initialize` returned 401 (not signed in): amplitude, confluence, datadog, datadog-gov, jira.
  - An allowlisted read tool returned 401 (not signed in): gmail `list_labels`, google-calendar `list_calendars`, google-drive `list_recent_files`.
  - `tools/list` answered, but no allowlisted read tool exists yet: google-docs, google-sheets, google-slides. Each is `needs-auth` by design.
- **B2, Cursor desktop (step `14`).** The Cursor desktop app is not installed on this VM. The Cursor result is file-based only.
- **B3, `claude mcp list` (step `13`).** Claude Code's health check does not perform sign-in, so it cannot show `ok` either.

## Video

`ptai-877-live-proof.mp4` (1280x840, H.264, about 44 s). It was rendered from the asciinema capture of `run-live-proof.sh` (`/tmp/live-proof/session.cast`, the same run as the steps above). Idle gaps are compressed, and each page is held on screen long enough to read. The terminal pages are the captured output replayed through a terminal emulator. The title card and the result card are text written for this record that summarises the run. The header and footer carry the proof tier.

## Secrets

No token, cookie, or Authorization header was printed or written. The recording and every step output were scanned for `bearer`, `authorization`, `x-access`, `token`, `ghp_`, `sk-`, `eyJ`, and `secret`. The scan found no matches. The git remote URL was never printed.

## Appendix: driver script, verbatim

The driver was run under asciinema. It is not committed to the repo.

```text
#!/usr/bin/env bash
# Live proof driver for connect-mcp. Runs the real CLI commands in a scratch HOME.
# Each step writes its command, verbatim output, and exit code under $OUT.

SKILL=/workspace/skills/engineering/agent-tooling/connect-mcp
OUT=/tmp/live-proof/steps
rm -rf "$OUT"
mkdir -p "$OUT"
export PATH="$HOME/.local/claude-cli/node_modules/.bin:$HOME/.local/bin:$PATH"
SCRATCH=$(mktemp -d /tmp/connect-mcp-home.XXXXXX)
echo "$SCRATCH" > /tmp/live-proof/scratch-home.path

run() {
  local id=$1 cmd=$2
  printf '%s\n' "$cmd" > "$OUT/$id.cmd"
  printf '\n$ %s\n' "$cmd"
  (cd "$SKILL" && bash -c "$cmd") > "$OUT/$id.out" 2>&1
  local rc=$?
  printf '%s\n' "$rc" > "$OUT/$id.rc"
  cat "$OUT/$id.out"
  printf '[exit %s]\n' "$rc"
}

run 00-preflight "git -C /workspace rev-parse HEAD && git -C /workspace status --short && echo clean-check-done && claude --version"
run 01-detect-as-is "HOME=$SCRATCH python3 scripts/connect.py detect"
run 02-seed-cursor-appdir "mkdir -p $SCRATCH/.config/Cursor && echo seeded-app-data-dir"
run 03-detect-after-seed "HOME=$SCRATCH python3 scripts/connect.py detect"
run 04-plan-both "HOME=$SCRATCH python3 scripts/connect.py plan"
run 05-apply-first "HOME=$SCRATCH python3 scripts/connect.py apply"
run 06-verify-live "HOME=$SCRATCH python3 scripts/connect.py verify"
run 07-reconcile "python3 scripts/connect.py reconcile"
run 08-fingerprint-before-second-apply "find $SCRATCH -type f -exec sha256sum {} + | sort"
run 09-apply-second "HOME=$SCRATCH python3 scripts/connect.py apply"
run 10-fingerprint-after-second-apply "find $SCRATCH -type f -exec sha256sum {} + | sort"
run 11-no-change-diff "diff /tmp/live-proof/steps/08-fingerprint-before-second-apply.out /tmp/live-proof/steps/10-fingerprint-after-second-apply.out && echo no-file-changed"
run 12-negative-control-unknown-server "python3 scripts/connect.py verify --server no-such-server"
run 13-claude-mcp-list "HOME=$SCRATCH claude mcp list"
run 14-cursor-mcp-json "cat $SCRATCH/.cursor/mcp.json"

echo
echo "=== run complete; scratch HOME recorded in /tmp/live-proof/scratch-home.path ==="
```
