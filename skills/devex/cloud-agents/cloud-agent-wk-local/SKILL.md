---
name: cloud-agent-wk-local
description: >-
  Cursor Cloud Agent VMs only (HOSTNAME=cursor). Bring up a wk-local consumer
  stack from this checkout (wk plugin install local, wk local up
  --no-resource-limits). STOP unless cloud-agent-setup classified a consumer
  and you can quote a repo-documented wk local command. Do not use for
  producer fragments, Hub codegen, or laptops. Do not invent -p/-f.
metadata:
  owner: taylorweil
  version: "0.3.2"
  status: destesting-canary
  audience: cursor-cloud-agents
---

# wk-local consumer stacks on Cursor Cloud Agents

**Laptop / desktop: stop.** Resource limits on compose exist to protect shared
developer machines. This skill is for Cloud Agent microVMs
(`HOSTNAME=cursor`) that lack a usable cgroup memory controller.

Prefer wk-local for **consumer** service-repo Docker stacks. Do not hand-roll
per-service MySQL/NATS recipes when wk-local is available. Do not `wk local up`
from this checkout when `.wk-local/` is only a producer fragment.

Need dockerd first? Read `cloud-agent-docker`. Do not paste DinD apt recipes
here.

## Gate

If the repo has no `.wk-local/` directory, stop — this skill does not apply.

If `.wk-local/` exists, classify before continuing (see `cloud-agent-setup`
three Docker jobs):

| Job | Continue with this skill? |
|-----|---------------------------|
| **Consumer stack** (docs/`Makefile` run `wk local …` from **this** checkout) | Yes |
| **Codegen / Hub one-shot** (`.cursor/docker-up.sh`, Hub image in `install`) | **No.** Use `cloud-agent-docker` only. |
| **Producer fragment** (sibling `WK_LOCAL_DIR` / `launch_local.sh`, compose `depends_on` services not defined in this file) | **No.** Do not `wk local up` here. |

**STOP unless** `cloud-agent-setup` classified this checkout as a **consumer**
and you can quote a repo-documented `wk local` command from this checkout.

## Independent of `repositoryDependencies`

`wk local up` is **not** blocked by missing private GitHub token scope. When
the repo documents a public/`empty` stack, bring it up even if `go mod
download` still fails. Do not defer until a second setup agent unless the
stack itself needs private Drydock images you cannot pull yet.

## Install the local plugin (consumer only)

The plugin name is `local`, not `wk-local`:

```sh
wk plugin install local
```

Invoke as `wk local …` (Makefiles expect the bare plugin via `~/.wk/bin`).

If `wk` is missing from PATH, follow `cloud-agent-setup`.

## Bring up the stack

Always use on Cloud Agents:

```sh
wk local up --no-resource-limits
```

Add repo-documented **profiles** (`-p=…`) and **features** (`-f=…`) when the
Makefile or docs specify them. Do **not** invent or copy flags across repos.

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
**repo Makefile / README** for tests that depend on the stack. Do not invent
health checks.
