---
name: connect-mcp
description: >
  Connect an AI client to the Workiva hosted MCP servers, then check each one
  answers after sign-in. Scripts Cursor desktop and Claude Code, and gives
  click-through steps for claude.ai, Claude Desktop, and Cloud Agents. Use when
  someone asks to set up, connect, or check their MCP servers.
disable-model-invocation: true
metadata:
  owner: ai-enablement
---

# Connect MCP servers

The servers live in `references/servers.json`, one entry per server with a `name` and a
`url`. It is the only list. Copy names and URLs from it and nowhere else, so a server added
there reaches every client. Its `routes` table says who runs each server, which tells you
whose sign-in page to expect. Workiva runs the proxy routes, Google runs its own servers,
and Amplitude runs its own. Local servers are not listed yet, and the file says so in its
`todo`.

## Pick your path

| Client | Path |
| --- | --- |
| Cursor desktop | Scripted |
| Claude Code | Scripted |
| claude.ai | Click-through |
| Claude Desktop | Click-through |
| Cloud Agents | A team admin adds each server, then each user signs in |

The scripted path needs a shell with Python 3. Without a shell, follow the click-through
steps for your client and check each server from inside it, as the last section describes.

## Scripted path for Cursor desktop and Claude Code

Run these from this skill's directory, in order.

```bash
python3 scripts/connect.py detect
python3 scripts/connect.py plan
python3 scripts/connect.py apply
```

`detect` names each client it found and the evidence. It ignores `~/.cursor` and
`~/.claude` on their own, because the plugin installer creates both on any machine.

`plan` gives every server one action per client and writes nothing.

| Action | Meaning |
| --- | --- |
| `add` | `apply` will write it |
| `present` | The client already has this URL, under this name or another |
| `conflict` | The client has this name pointing somewhere else, so `apply` leaves it |
| `via-plugin` | An installed plugin already carries this URL, so `apply` skips it |
| `blocked` | The config cannot be read, a local command is missing, or the client's plugins cannot be read |

`apply` writes only the `add` rows. It merges by name, keeps every other key in the file,
and writes through a temp file and a rename, so a crash leaves the old file whole. A second
run changes nothing and prints the same lines. A `conflict` stays until you fix it by hand.

Then sign in to each new server in the client.

- In Cursor desktop, open Customize in the sidebar, then MCPs. Turn each new server on with
  its toggle and follow the sign-in prompt.
- In Claude Code, run `/mcp`, pick the server, and choose Authenticate.

Then check the servers.

```bash
python3 scripts/connect.py verify
```

Each line names the path the check took.

| Path | What verify does |
| --- | --- |
| `client-native` | Claude Code runs the server's one allowlisted read tool through `claude -p`, so the sign-in Claude Code already holds is used. Verify reads the result and never the stored credential. It needs `claude` on PATH and the same server name and URL in `~/.claude.json`. Each such server costs one model call, with no dollar cap and no turn cap. Claude Code 2.1.303 has no turn option, and its only spend option ended a run before the read tool returned, so verify does not set one. The 180-second timeout limits time, not spend. A run that ends without the read tool's result is `unreachable` and names the result subtype, and a success with no result is `needs-auth`. |
| `env-token` | The override. Set `CONNECT_MCP_TOKEN_<NAME>`, for example `CONNECT_MCP_TOKEN_GOOGLE_DRIVE`, and verify calls the read tool with that token. It never prints one. |
| `none` | No sign-in path. Verify makes an unauthenticated call, so it reports `needs-auth` unless the server answers without sign-in. Cursor desktop has no client-native path yet, and a server that an installed plugin supplies is also checked here. |

`Connected` in `claude mcp list` does not prove a sign-in, and verify does not use it. Pass
`--no-client` to skip the Claude Code path and its model calls.

Uncapped spend is an accepted exposure for now, one model call per server with an allowlisted read tool. Whether to keep it, or to set a cap that cannot end a run before its tool result, is a product decision that is still open.

Verify exits 0 only when every server it checked is `ok`. Any `needs-auth`, `broken`, or `unreachable` line exits 1, the same as an unknown server name. Until the allowlist gives `amplitude`, `datadog-gov`, `google-docs`, `google-sheets`, and `google-slides` a read tool, a run without `--server` exits 1 even when you are signed in to everything. Check those servers one at a time, or treat that exit as expected.

## Click-through path for claude.ai

1. Open Settings, then Connectors.
2. Select Add custom connector.
3. Enter one server's `name` and `url` from `references/servers.json`, then select Add.
4. Select Connect and finish the sign-in page.

Repeat for each server. On a Team or Enterprise plan, an organization owner may have to add
the connector before members can connect it.

## Click-through path for Claude Desktop

Claude Desktop uses the same connector settings as claude.ai. Open Settings, then Connectors,
select Add custom connector, enter one server's `name` and `url`, select Add, then Connect.
Its `claude_desktop_config.json` file is for local servers and does not take these.

## Cloud Agents

Cloud Agents take MCP servers from the Cursor dashboard. Writing a file on a machine or in a
repo does not add one. The team list belongs to `<cloud-agents-mcp-owner>`, and that team's
manager enables it. Do not assume a server is there until the owner confirms it.

A team admin adds each server once.

1. Open the Cursor dashboard, then Plugins & MCPs.
2. Under Team MCP Servers, add the server with its `name` and `url` from
   `references/servers.json`. Cloud Agents accept HTTP and stdio servers only.
3. Optionally select Add to Team Marketplace, so the same servers appear in Cursor desktop.

Each user then signs in once per server, because sign-in is per user even for a team server.
Sign in when cursor.com/agents asks, or from its MCP dropdown. A server whose sign-in fails
shows an `mcp_auth_error` event on the run, and that run skips the server's tools.

## Verify statuses

| Status | Meaning | What to do |
| --- | --- | --- |
| `ok` | Connected. The allowlisted read tool answered. | Nothing |
| `needs-auth` | Sign in or re-authorize. A 401 or 403 before sign-in is expected, not broken. A server with no allowlisted read tool also reports it, because sign-in could not be confirmed. | Sign in in the client, then verify again |
| `broken` | The server answered with another error, or with something that is not MCP. | Send the detail line to the server's owner |
| `unreachable` | The connection failed. | Check the network or VPN, then verify again |

## Checking a server from inside a client

`references/read-only-allowlist.json` names one read tool per server and the arguments to
call it with. `verify` calls only that tool. Inside a signed-in client, ask its agent to call
the same tool with the same arguments. A normal result means connected. A sign-in prompt or
an authorization error means `needs-auth`. Call nothing else from that file, and nothing whose
entry has no tool.

## Still draft

Every allowlist entry carries a `todo` naming the step that confirms it with a real token.
`<cloud-agents-mcp-owner>`'s team finishes those. `apply` writes `{"type": "http", "url": ...}` for a hosted server.
Cursor's documentation shows `url` alone for remote servers, and nobody has yet confirmed in
Cursor desktop that the `type` key is accepted. The Claude Code plugin cache layout that `plan`
reads has not been checked against a live install either.
