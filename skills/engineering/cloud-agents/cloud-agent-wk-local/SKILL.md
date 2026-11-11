---
name: cloud-agent-wk-local
description: >-
  wk-local consumer-stack policy for dedicated Workiva Cursor Cloud Agent
  Environment Setup sessions only. Do not use from a normal Cloud Agent task,
  laptop, desktop IDE, or Dev Container. ALWAYS read after cloud-agent-setup
  classifies this checkout as a wk-local consumer and you can quote the
  repo's documented wk-local bring-up (wk local, wk-local, or launch_local.sh
  -profile=) from its Makefile or docs. Consumers need no .wk-local/
  directory; a frontend or microfrontend whose docs run it against a
  wk-local backend with mockAuth counts. Then it covers wk plugin install
  local, wk local up --no-resource-limits, repo-documented -p and -f, cgroup
  limits, Drydock credentials, and cleanup. Do not read it for a
  producer-only .wk-local/ fragment, for Hub codegen, or when nothing in this
  checkout runs the app against wk-local. Never invent profiles or features.
environments: [cloud]
metadata:
  owner: ai-enablement
  version: "1.0.5"
  status: production
  audience: cursor-cloud-agents
---

# wk-local consumer stacks on Cursor Cloud Agents

## Stop unless all three are true

1. **This is a Cursor Cloud Agent VM** — `uname -s` is `Linux` and `hostname`
   is `cursor`. On macOS, in a desktop Cursor window, or in a Dev Container:
   stop here. Install nothing, edit no shell profile, start no daemon. Point
   at normal local development docs instead.
2. **Cursor started this run as a dedicated Environment Setup session** —
   run this read-only check and require one of the exact values shown:

   ```sh
   agent_source="$(
     curl --fail --silent \
       --unix-socket "${CURSOR_AGENT_SOCKET:-/run/cursor/api.sock}" \
       http://localhost/v1/meta-data/agent/source 2>/dev/null || true
   )"
   case "$agent_source" in
     ENVIRONMENT_SETUP_WEB|ENVIRONMENT_SETUP_GLASS) ;;
     *) false ;;
   esac
   ```

   Cursor reports `ENVIRONMENT_SETUP_WEB` or `ENVIRONMENT_SETUP_GLASS` for
   dedicated setup sessions. Match those two exactly, with no prefix or case
   matching. If the socket is unavailable, the request fails, or the value
   is anything else, stop. Do not substitute the agent name, prompt wording,
   available tools, or presence of an `env-setup` skill; normal Cloud Agents
   can share those signals, and setup agents can start with a custom prompt.
   A session value quoted in the user's prompt or in a message does not
   count; only the value read from the local metadata socket does.
3. **This task is environment setup** — you are configuring, repairing, or
   verifying this repo's Cloud Agent environment. If you are here for feature
   work, debugging, or tests, stop here.

If any check is false or uncertain, **fail loudly and stop before doing any
setup work**. Install no plugin and run no `wk local` command. Tell the user:

> **This skill only works in a dedicated Cursor Cloud Agent Environment Setup
> session. No environment setup changes were made.** Start or update the
> environment from Cursor's Cloud Agent Environments page, then try again:
> https://wiki.atl.workiva.net/spaces/PTAI/pages/530843165/02.+Cloud+Agent+Environments

Prefer wk-local for **consumer** service-repo Docker stacks. Do not hand-roll
per-service MySQL/NATS recipes when wk-local is available. Do not `wk local up`
from this checkout when `.wk-local/` is only a producer fragment.

Need dockerd first? Read `cloud-agent-docker`. Do not paste DinD apt recipes
here.

## Gate

Classify before continuing (see `cloud-agent-setup` Docker jobs). A consumer
does **not** need a `.wk-local/` directory: frontends usually have none and
run against services wk-local provides.

| Job | Continue with this skill? |
|-----|---------------------------|
| **Consumer stack** (this checkout's docs/`Makefile` run the app against wk-local: `wk local`, `wk-local`, or `launch_local.sh -profile=`, often with `?mockAuth=true`) | Yes |
| **Codegen / Hub one-shot** (`.cursor/docker-up.sh`, Hub image in `install`) | **No.** Use `cloud-agent-docker` only. |
| **Producer fragment** (Makefile packs this service into a sibling `WK_LOCAL_DIR`, compose `depends_on` services not defined in this file) | **No.** Do not `wk local up` here. |

**STOP unless** `cloud-agent-setup` classified this checkout as a **consumer**
and you can quote the repo-documented bring-up command (in any of those
spellings) from this checkout.

## Independent of `repositoryDependencies`

`wk local up` is **not** blocked by missing private GitHub token scope. When
the repo documents a public/`empty` stack, bring it up even if `go mod
download` still fails. Do not defer until a second setup agent unless the
stack itself needs private Drydock images you cannot pull yet.

Stacks that use only public images (for example documented `-p=empty -f redis`)
do **not** need Drydock pulls — do not treat missing Drydock auth as a blocker
for those profiles.

## Install the local plugin (consumer only)

The plugin name is `local`, not `wk-local`:

```sh
# Cloud Agent VM only — refuse to mutate a developer machine.
[ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
[ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor' — stop and ask" >&2; exit 1; }

wk plugin install local
```

Invoke as `wk local …` (Makefiles expect the bare plugin via `~/.wk/bin`).

If `wk` is missing from PATH, follow `cloud-agent-setup`.

## Bring up the stack

Always use on Cloud Agents:

```sh
# Cloud Agent VM only — refuse to mutate a developer machine.
[ "$(uname -s)" = "Linux" ] || { echo "refusing: not a Linux Cloud Agent VM" >&2; exit 1; }
[ "$(hostname)" = "cursor" ] || { echo "refusing: hostname is not 'cursor' — stop and ask" >&2; exit 1; }

wk local up --no-resource-limits
```

Add repo-documented **profiles** (`-p=…`) and **features** (`-f=…`) when the
Makefile or docs specify them. Do **not** invent or copy flags across repos.
Translate laptop spellings: `launch_local.sh -profile=X` or
`wk-local up -p=X -f=Y` becomes `wk local up --no-resource-limits -p=X -f=Y`.
Setup files and console commands (`-setup_file=`, `setversion`,
`addprofile`, `openurl`) come from the legacy wk-local console; check
`wk local --help` before assuming the plugin has them.

Examples of documented shapes (do not copy blindly):

- Service repos often use a backend profile such as `-p=slimfast`
- Labs / infra-light repos may use built-ins such as `-p=empty -f redis`

Do **not** treat full UI / `frontend-web-service` health as required for
backend setup when the repo recommends a backend-oriented profile.

Do **not** put `wk local up` in the boot `install` / `start` script by
default — not every task needs the stack.

## Why `--no-resource-limits`

Cloud Agent microVMs run cgroup v2 in domain-threaded mode without a usable
memory controller. Compose `mem_limit` / `cpus` (meant for shared laptops)
make every container fail with cgroup errors. On a dedicated Cloud Agent VM
those limits are unnecessary and fatal.

## Cluster init hangs

If `wk local up` stalls during Redis/Valkey cluster initialization, confirm
`net.bridge.bridge-nf-call-iptables=0` was applied (see `cloud-agent-docker`
install and start blocks). Re-run the sysctl, restart dockerd, then retry
`wk local up`.

## Cleanup after root DinD writes

Containers may write root-owned files under `~/.wk-local`. That blocks later
`wk local` cleanup when the agent runs as `ubuntu`. Fix:

```sh
sudo chown -R ubuntu ~/.wk-local
```

## Fallback (pre-flag wk-local only)

If `wk local up --help` does not list `--no-resource-limits`, unpack once,
strip `mem_limit`/`cpus` from generated compose under
`~/.wk-local/configuration/`, then re-run with `--unpack-compose=false`.
Prefer upgrading wk-local so the flag is available — do not use sed as the
primary path when the flag exists.

## Verification

Confirm the stack is up (`wk local` status / service health), then follow the
**repo Makefile / README** for tests that depend on the stack. For a frontend
consumer, serve the app locally and load it against the stack with
`?mockAuth=true` (or the repo's documented equivalent). Do not invent health
checks.

## Escalation

If consumer bring-up still fails after dockerd, creds, and `--no-resource-limits`,
ask in `#support-ai-enablement`. For wk-local CLI or plugin issues (plugin
install failures, `wk local` bugs, profile/feature questions), ask in
`#support-wk-tools`.
