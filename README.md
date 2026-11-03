# agent-skills

The Engineering domain's governed repository of reusable AI agent skills. Skills developed here are owned by the engineering community and follow the agentskills.io SKILL.md spec. Skills promoted to the promoted/ folder are automatically packaged as plugins and distributed through the Workiva AI Marketplace.

## Purpose

This repository defines the **standard, endorsed way of working with AI agents** at Workiva.

---

## Connecting the LaunchDarkly MCP server

The LaunchDarkly skills call the `launchdarkly` MCP server. Its only approved URL is `https://app.wdesk.com/s/mcp-proxy/launchdarkly/mcp`. Declare it in your agent's MCP configuration:

```json
{
  "mcpServers": {
    "launchdarkly": {
      "type": "http",
      "url": "https://app.wdesk.com/s/mcp-proxy/launchdarkly/mcp"
    }
  }
}
```

What this repository can and cannot say:

- Measured: the Workiva AI Marketplace plugins in the local plugin cache declare other proxy servers with the same pattern (`type: http`, `https://app.wdesk.com/s/mcp-proxy/<name>/mcp`, no auth header). The jira and datadog-gov entries were checked. No LaunchDarkly entry was found in that cache.
- Inferred: the proxy handles sign-in, because the declarations carry no credentials. The sign-in flow is not documented here.
- Not in this repository: the marketplace plugin's `mcp.json`. It is maintained in the Workiva AI marketplace, outside this repository.

Without the connection, the skills use the LaunchDarkly UI for every step that would call the server, and say so.

## Workiva AI Marketplace plugins

[`marketplace.yaml`](./marketplace.yaml) groups skills into plugins. The [Workiva/ai-marketplace](https://github.com/Workiva/ai-marketplace) nightly sync reads it from the published `@workiva/agent-skills` package and publishes each plugin as `eng-<plugin-key>`, so changes appear in the marketplace after the next release of this package.

| Plugin | Marketplace name | Skills |
|---|---|---|
| Frontend Development | `eng-frontend-development` | `add-analytics`, `typescript-development` |
| Agent Readiness | `eng-agent-readiness` | `agentic-repo-optimizer` |
| Architecture | `eng-architecture` | `akf-architecture-assessment`, `workiva-api-design-system` |
| LaunchDarkly | `eng-launchdarkly` | `launchdarkly-flag-command`, `launchdarkly-flag-create`, `launchdarkly-flag-discovery`, `launchdarkly-flag-cleanup`, `launchdarkly-flag-drift`, `launchdarkly-flag-qualitative-feedback-setup`, `launchdarkly-metric-choose`, `launchdarkly-metric-create`, `launchdarkly-metric-instrument`, `launchdarkly-onboarding`, `launchdarkly-sdk-install`, `launchdarkly-sdk-detect`, `launchdarkly-sdk-plan`, `launchdarkly-sdk-apply` |
| Dart to TypeScript Migration | `eng-dart-to-typescript-migration` | `dart-to-ts-migration` |
| Workiva Cloud Agent env setup | `cloud-agent-setup` (Cursor only) | `cloud-agent-setup`, `cloud-agent-docker`, `cloud-agent-wk-local` |

The `cloud-agents` plugin is the exception to the `eng-<plugin-key>` naming: ai-marketplace publishes it as `cloud-agent-setup`, for Cursor only, through an override on its side.

To publish a skill through the marketplace, add its path (relative to `skills/`) to a plugin's `skills` list. Each plugin needs a `name`, a `description`, and at least one skill; two skills in one plugin cannot share a folder name.

---

## Installing skills

Skills live in **nested folders** under [`skills/`](./skills) (by domain, team, and topic). **There is no supported command to install the entire repository at once.** You choose how much to pull in:

- **A domain or topic folder** — installs every skill under that path (for example, all frontend skills under `skills/engineering/frontend`).
- **A single skill folder** — installs only that skill (a leaf directory containing `SKILL.md` or `skill.md`).

Example — install all skills under `skills/engineering/frontend`:

```sh
pnpx skills install https://github.com/Workiva/agent-skills/tree/master/skills/engineering/frontend
```

Example — install just the `typescript-development` skill (GitHub tree URL or repo shorthand):

```sh
pnpx skills install https://github.com/Workiva/agent-skills/tree/master/skills/engineering/frontend/typescript-development
```

```sh
pnpx skills add workiva/agent-skills/skills/engineering/frontend/typescript-development
```

**Skills that use other skills.** Some skills call others and stop with a message when one is missing. For example, `pr-lifecycle` uses `pr-plan`, `pr-prepare`, `pr-qa` and `pr-description-sync`. Install the whole `skills/devex/local-development` folder to get them together. If you upgrade a single skill, install the skills it names as well:

```sh
pnpx skills install https://github.com/Workiva/agent-skills/tree/master/skills/devex/local-development/pr-plan
```

Analytics guidance (instrumenting code with the Workiva analytics SDK) is not in this repository. Use the Analytics plugin (`wk-analytics`) in the AI Marketplace, which is maintained in [`Workiva/analytics`](https://github.com/Workiva/analytics).

Browse the [`skills/`](./skills) tree to pick a folder or a specific skill path.

---

If a skill is in this repo, it is:
- ✅ Vetted
- ✅ Reviewed by domain owners
- ✅ Maintained
- ✅ Safe to recommend broadly

This is **not** a general-purpose or experimental repository.

---

## What belongs here

This repo contains skills that:
- Represent **best practices ("the Workiva way")**
- Provide **broad value across teams**
- Work across supported tools (e.g. Claude Code, Cursor, Copilot)
- Have clear ownership and maintenance expectations

Examples:
- Technology standards
- Common development or debugging patterns
- Incident investigation workflows
- Shared engineering/product/UX workflows

---

## What does NOT belong here

This repo is **not a playground**.

Do NOT add:
- Experimental or unproven skills
- Team-specific or niche workflows
- One-off scripts or personal utilities
- Skills without clear ownership

👉 Experimental and team-specific skills should live in:
- Team repositories
- Community / low-governance repos (e.g. WKAI coding repo)

---

## How to contribute

All contributions go through pull requests and must meet the standards in [`CONTRIBUTING.md`](./CONTRIBUTING.md).

---

## Published package contents

The `@workiva/agent-skills` npm package contains only `skills/`, `marketplace.yaml`, and this README, as set by the `files` field in [`package.json`](./package.json). Skill `evals/` directories and Python bytecode (`__pycache__/`, `*.pyc`) stay in the repository for local development but are not published. Skill runtime files such as `general-skill-creator/eval-viewer/` are published.

Run `pnpm test:pack` to build the tarball and check it. The check fails if the tarball contains an excluded path or is missing a skill listed in `marketplace.yaml`. CI runs the same check on every pull request.

---

## Governance

This repository uses **lightweight but intentional governance**:
- Domain-based ownership
- PR reviews for all changes
- Clear promotion criteria
- Ongoing maintenance expectations

See [`CONTRIBUTING.md`](./CONTRIBUTING.md) for contribution requirements, review criteria, ownership expectations, and removal guidance.

---

## Lifecycle

Skills typically follow this path:

Experiment (elsewhere)
→ Proven useful
→ Submitted here
→ Reviewed + approved
→ Recommended


This repo is the **final stage** — not the starting point.

---

## Guiding principles

- **Clarity over completeness**  
  This repo should stay small and high-signal.

- **Quality over quantity**  
  A few great skills are better than many mediocre ones.

- **Adoption over theory**  
  Skills should reflect real usage, not ideas.

- **Ownership matters**  
  Every skill must have a clear maintainer.

---

## Future considerations

We will continue evolving:
- Skill discoverability and organization
- Adoption tracking
- Tooling/framework support

---

## Questions / Discussion

Use Issues, PRs or async discussion in [#ai-code-assistant-community](https://slack.com/app_redirect?channel=ai-code-assistant-community) to propose changes or improvements.