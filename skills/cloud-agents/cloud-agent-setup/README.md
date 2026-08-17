# Cloud Agent setup plugin skills

Org-level Cursor Cloud Agent environment policy for Workiva repos. These
skills teach setup agents how to authenticate, classify Docker jobs, honor
committed `install` / `start` scripts, and avoid laptop footguns.

Authoring home: `skills/cloud-agents/cloud-agent-setup/` in
`Workiva/agent-skills`. The same tree is copied into the `cloud-agent-setup`
marketplace plugin in `Workiva/ai-marketplace`. Do not author skills only in
the marketplace repo.

## Why `cloud-agents` domain (not `devex/local-development`, not `promoted`)

| Path | What it means | These skills? |
|------|----------------|---------------|
| `skills/devex/local-development/` | Laptop engineer workflows (`draft-pr`, `monitor-ci`, …) | **No.** Installing that tree on a laptop would dump DinD `apt-get docker-ce` recipes onto developer machines. |
| `skills/cloud-agents/cloud-agent-setup/` | `cloud-agent-setup` plugin skill bundle | **Yes.** One plugin folder, three skills. |
| `skills/promoted/…` | Auto-packaged to prod Workiva AI Marketplace | **Not until** blast radius is proven and owners sign off. |

## Skill map

Three skills. Dependency parsing lives in a reference file the setup skill
points at — not a fourth injected skill (injection budget).

| Skill | Job | When |
|-------|-----|------|
| `cloud-agent-setup` | Entry: auth, `install` vs `start`, Dart Save, two-phase `repositoryDependencies`, classify Docker jobs, honor committed scripts | Every Cloud Agent env-setup |
| `cloud-agent-docker` | DinD install/start. Prefer `.cursor/docker-up.sh`. **No `.wk-local/` required.** | Hub codegen or any dockerd need |
| `cloud-agent-wk-local` | Consumer `wk local up --no-resource-limits` only | After setup classified a **consumer** |

Read order: `cloud-agent-setup` first. Then `cloud-agent-docker` when any
job needs dockerd. Then `cloud-agent-wk-local` only for a consumer stack.

## Laptop install

Required marketplace plugins can land these skills on a desktop Cursor.
Every skill fails closed unless `HOSTNAME=cursor` (Linux microVM). Do not
`apt-get install docker-ce`, rewrite `~/.bashrc`, or run `wk local up` on a
Mac or in a Dev Container.

## Escalation

When environment setup fails after following these skills, ask in
`#support-ai-enablement`.

## Future: keep bundles small

DinD bash blocks and `wk login` choreography belong in a `wk` plugin
(`wk ca`) once that ships. Skills should become thin policy: classify the
job, prefer repo `docker-up.sh`, point at the plugin command.
