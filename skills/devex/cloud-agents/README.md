# Cloud Agent skills (destesting canary)

Org-level Cursor Cloud Agent environment policy. **Not production.** Do not
copy these into `skills/promoted/` and do not publish to prod
`ai-marketplace`.

Distribution today is the destesting plugin `wk-cca-env-setup-canary`
(Cursor id `51161007`) in `Workiva/ai-marketplace-dev`. Authoring home is
this folder. Marketplace copies the skill trees; do not author only in the
marketplace repo.

## Why this folder (not `local-development`, not `promoted`)

| Path | What it means | These skills? |
|------|----------------|---------------|
| `skills/devex/local-development/` | Laptop engineer workflows (`draft-pr`, `monitor-ci`, …) | **No.** `pnpx skills install` of that tree would dump DinD `apt-get docker-ce` onto laptops. |
| `skills/devex/cloud-agents/` | Cloud Agent VM capability | **Yes.** Topology by audience, not by plugin packaging. |
| `skills/engineering/…` | Governed, installable via `pnpx skills`, **not** auto a marketplace plugin | Later, after destesting scores. Still not prod marketplace. |
| `skills/promoted/…` | `package.json` `"files": ["skills/promoted"]` — auto-packaged to **prod** Workiva AI Marketplace | **Never** until blast radius is proven and MCP/API story is settled. |

`cloud-agent-plugin/` as a folder name describes distribution shape, not the
job. Keep plugin packaging in `ai-marketplace-dev`; keep skill names about
the Cloud Agent VM.

## Skill map

Three skills, not four. Destesting `/env-setup` often dropped a fourth
entry from `<agent_skills>`. Dependency parsing lives in a reference file
the setup skill points at.

| Skill | Job | When |
|-------|-----|------|
| `cloud-agent-setup` | Entry: auth, `install` vs `start`, Dart Save, two-phase `repositoryDependencies`, classify Docker jobs, honor committed scripts | Every Cloud Agent env-setup |
| `cloud-agent-docker` | DinD install/start. Prefer `.cursor/docker-up.sh`. **No `.wk-local/` required.** | Hub codegen or any dockerd need |
| `cloud-agent-wk-local` | Consumer `wk local up --no-resource-limits` only | After setup classified a **consumer** |

MCP tool names (`get_setup_guide`, …) were a bake-off contract, not a
production skill name. Do not rename again after destesting indexes this
tree.

## Laptop install

This plugin can land on a desktop Cursor because destesting sets it
**Required**. Every skill must fail closed unless `HOSTNAME=cursor`.

Do not:

- `apt-get install docker-ce` on a Mac
- rewrite `~/.bashrc` for `~/.wk/bin`
- run `wk local up --no-resource-limits` on a laptop (that flag exists
  because Cloud Agent cgroup v2 cannot honor compose `mem_limit`)

## Accuracy: Docker without wk-local

A checkout that needs a public Hub image during `install` and has **no**
`.wk-local/` must still reach `cloud-agent-docker`. The old
`get-wk-local-setup-guide` gated DinD on `.wk-local/` and told those
agents to stop. Classification stays in `cloud-agent-setup`; the recipe
does not.

## Future: keep bundles small

DinD bash blocks and `wk login` choreography belong in a `wk` plugin
(likely `wk ca`) once that ships. Skills should become thin policy:
classify the job, prefer repo `docker-up.sh`, point at the plugin command.
Do not move scripts in this canary.

Living policy for API/`POST /v1/agents` remains `workiva-env-setup` MCP.
Dashboard destesting is the only path that reliably injects this plugin.

## Canary token

`PTAI-269-CANARY-20260814-032` — agents must echo it on first reply so we
can score whether destesting `/env-setup` injected this revision.
