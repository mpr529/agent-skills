# Connect your AI client to the Workiva MCP servers

This quickstart connects one AI client to the Workiva MCP servers. Follow it once. Each step is marked. VERIFIED means a check in this repo proves the step, and the check is named. UNVERIFIED means the step needs a person, a token, a desktop app, or a team admin, and the line under it says what is unverified and why.

## What you get

After you connect, your client can use the tools of each server you turn on. Your agent can call those tools for you. Each server asks you to sign in, so you sign in once per server.

UNVERIFIED. No live sign-in or desktop app ran in this harness. A person with a signed-in account has to confirm that the tools show up in the client.

## Pick your client

Find your client below and follow its path.

- Cursor desktop uses the scripted path.
- Claude Code uses the scripted path.
- claude.ai uses the click-through path.
- Claude Desktop uses the click-through path.
- Cloud Agents uses the click-through path, and it starts with a team admin step.

UNVERIFIED. The Cloud Agents path needs a team admin, and its server list is not confirmed. See the Cloud Agents section before you rely on it.

## Scripted path for Cursor desktop and Claude Code

You need a shell with Python 3. Run each command from the connect-mcp skill folder, the folder that holds `SKILL.md`.

### Step 1. Detect your clients

Run the detect command.

```bash
python3 scripts/connect.py detect
```

Each client prints `found` with the evidence it saw, or `not found`. The `.cursor` and `.claude` folders alone do not count as evidence, because the skills installer creates them.

VERIFIED. The named check is `tests/connect-mcp/test_connect_mcp.py`, with the cases `detect-empty-home`, `detect-installer-dirs-only`, and `cursor-on-path`. The harness ran this on a scratch home, not on your machine.

### Step 2. Plan the changes

Run the plan command. It writes nothing.

```bash
python3 scripts/connect.py plan
```

The plan gives each server one action for each client. Only an `add` action writes anything. For the other actions, read the action table in [SKILL.md](SKILL.md).

VERIFIED. The named check is `tests/connect-mcp/test_connect_mcp.py`, with the harness cases `harness-cursor-only`, `harness-claude-code-only`, and `harness-both-conflict`. Each case compares the plan output with a fixture.

UNVERIFIED. The Claude Code plugin cache layout that plan reads has not been checked against a live Claude Code install.

### Step 3. Apply the changes

Run the apply command.

```bash
python3 scripts/connect.py apply
```

Each line says `configured` or `skipped`. Apply writes only the `add` rows. It keeps every other key in the config file. It leaves a `conflict` row alone, so you fix a conflict by hand.

For a hosted server, Cursor desktop gets an entry shaped like this. The placeholders stand in for the real name and URL.

```json
"<server-name>": { "type": "http", "url": "<server-url>" }
```

UNVERIFIED. The `"type": "http"` entry shape has not been tested in the Cursor desktop app. The check here proves only what apply writes to a fixture file.

VERIFIED. The named check is `tests/connect-mcp/test_connect_mcp.py`, with the cases `apply-keeps-unrelated-keys`, `apply-preserves-conflict`, and `apply-atomic`.

### Step 4. Apply a second time

Run apply again. It prints the same lines and changes nothing.

```bash
python3 scripts/connect.py apply
```

VERIFIED. The named check is `tests/connect-mcp/test_connect_mcp.py`, with the cases `apply-twice-identical` and `apply-present-only-no-write`.

### Step 5. Sign in to each new server

Open your client and sign in to each server that apply added.

- In Cursor desktop, open Customize in the sidebar, then MCPs. Turn on each new server and follow its sign-in prompt.
- In Claude Code, run `/mcp`, pick the server, and choose Authenticate.

UNVERIFIED. This step needs a signed-in Workiva account and a person at the desktop app. Neither was available to the harness.

### Step 6. Verify the servers

Run the verify command.

```bash
python3 scripts/connect.py verify
```

Verify prints one line for each hosted server. The line gives the server name, a status, the path it took (`client-native`, `env-token`, or `none`), and a detail. The next sections explain each status.

UNVERIFIED. A signed-in `ok` through `client-native` has not been seen. The selftest cases prove the mapping from Claude Code's output to each status, not a live sign-in. Without a token, verify reaches the live servers and gets the `needs-auth` answers you should expect before you sign in. No person with a signed-in account has run verify yet.

## Click-through path for claude.ai

UNVERIFIED. These menu labels come from the reference in [SKILL.md](SKILL.md). No one has checked them against the live claude.ai product, and the sign-in on each server is not tested here. A team plan admin step is also not tested.

1. Open Settings, then Connectors.
2. Select Add custom connector.
3. Copy one server's name and URL from [servers.json](references/servers.json) into the form, then select Add.
4. Select Connect and finish the sign-in page.
5. Repeat for each server.

On a Team or Enterprise plan, an organization admin may have to add the connector before members can connect it.

## Click-through path for Claude Desktop

UNVERIFIED. The labels match claude.ai, and no one has checked them in the Claude Desktop app. The sign-in is not tested here.

Open Settings, then Connectors. Select Add custom connector, enter one server's name and URL, select Add, then select Connect and finish the sign-in. Do not put these servers in `claude_desktop_config.json`. That file is for local servers.

## Cloud Agents

UNVERIFIED. The Cloud Agents MCP list is owned by `<cloud-agents-mcp-owner>`, and that team's manager enables it. The list is not confirmed enabled, so do not assume a Workiva server is on it. A team admin and a signed-in user are both needed, and neither ran here.

A team admin adds each server once.

1. Open the Cursor dashboard, then Plugins and MCPs.
2. Under Team MCP Servers, add each server with its name and URL from [servers.json](references/servers.json). Cloud Agents accept HTTP and stdio servers only.

Each user then signs in once per server. Sign in when Cloud Agents asks, or from its MCP dropdown. A server whose sign-in fails shows an `mcp_auth_error` event on the run, and that run skips the server's tools.

## How to read each verify status

Read the status first, then the detail on the same line. Verify prints one of four status words.

- `ok` means the server connected and its read tool answered. Nothing to do.
- `needs-auth` means the server wants a sign-in, or the server has no read tool to check. Go to the next section.
- `broken` means the server answered with another error, or with something that is not MCP. Send the detail line to the server's owner.
- `unreachable` means the connection failed. Check your network or VPN, then verify again.

UNVERIFIED. The selftest cases `verify-200-ok`, `verify-401-needs-auth`, `verify-500-broken`, and `verify-unreachable` prove how the code maps answers to these words. Without a token, the live servers answer 401 or answer a tool list with no read tool, and both map to `needs-auth`. A signed-in answer for `ok` has not been seen.

## What to do for needs-auth

1. Open [read-only-allowlist.json](references/read-only-allowlist.json) and find the server. If its `tool` is `null`, `needs-auth` is expected for that server, even after you sign in. Verify has no read tool to confirm your sign-in with.
2. If the server has a read tool, sign in to it in your client. Use the steps in the scripted path or the click-through path for your client.
3. Run verify again.
4. If the server still says `needs-auth` after you sign in, re-authorize it in your client. A 403 in the detail line means your sign-in lacks access. If re-authorizing does not help, ask the server's owner for access.

UNVERIFIED. Sign-in and re-authorization need a signed-in account and a person at your client. The selftest case `verify-no-tool-needs-auth` proves only the rule for a server with no read tool.

## Use your own token with verify (optional)

Verify uses a token only when you set one in an environment variable named `CONNECT_MCP_TOKEN_<NAME>`, where `<NAME>` is the server name in capitals with underscores. Verify never prints the token. Do not paste a token into a file, a chat, or a shared doc.

```bash
CONNECT_MCP_TOKEN_<NAME>=<your-token> python3 scripts/connect.py verify
```

UNVERIFIED. This needs your own token, which the harness does not have. The selftest case `verify-token-redacted` proves that verify does not print a token, and nothing else here is tested with a real token.

## Learn more

[SKILL.md](SKILL.md) is the reference. It has the plan actions, the full status table, and the Cursor desktop setup detail. [servers.json](references/servers.json) lists the hosted servers, and [read-only-allowlist.json](references/read-only-allowlist.json) names the read tool for each one.
