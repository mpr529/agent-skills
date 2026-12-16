# agent-skills

The Engineering domain's governed repository of reusable AI agent skills. Skills developed here are owned by the engineering community and follow the agentskills.io SKILL.md spec. Skills listed in [`marketplace.yaml`](./marketplace.yaml) are automatically packaged as plugins and distributed through the Workiva AI Marketplace.

## Purpose

This repository defines the **standard, endorsed way of working with AI agents** at Workiva.

---

## Workiva AI Marketplace plugins

[`marketplace.yaml`](./marketplace.yaml) groups skills into plugins. The [Workiva/ai-marketplace](https://github.com/Workiva/ai-marketplace) nightly sync reads it from the published `@workiva/agent-skills` package and publishes each plugin as `eng-<plugin-key>`, so changes appear in the marketplace after the next release of this package.

| Plugin | Marketplace name | Skills |
|---|---|---|
| Frontend Development | `eng-frontend-development` | `typescript-development` |
| Agent Readiness | `eng-agent-readiness` | `agentic-repo-optimizer` |
| Architecture | `eng-architecture` | `akf-architecture-assessment`, `workiva-api-design-system` |
| Engineering Standards | `eng-standards` | `customer-data-deletion` |
| Guided Review | `eng-guided-review` | `guided-review` |
| Skill Authoring | `eng-skill-authoring` | `general-skill-creator` |
| P&T Taxonomy | `eng-pt-taxonomy` | `workiva-pt-taxonomy` |
| Dart to TypeScript Migration | `eng-dart-to-typescript-migration` | `dart-to-ts-migration` |
| PR Browser QA | `eng-pr-browser-qa` | `pr-browser-qa` |
| Workiva Cloud Agent env setup | `cloud-agent-setup` (Cursor only) | `cloud-agent-setup`, `cloud-agent-docker`, `cloud-agent-wk-local` |

The `cloud-agents` plugin is the exception to the `eng-<plugin-key>` naming: ai-marketplace publishes it as `cloud-agent-setup`, for Cursor only, through an override on its side.

Questions and feedback about `guided-review`: [#rp-data-sharing](https://workiva.enterprise.slack.com/archives/CEE4UMDU3).

To publish a skill through the marketplace, add its path (relative to `skills/`) to a plugin's `skills` list. Each plugin needs a `name`, a `description`, and at least one skill; two skills in one plugin cannot share a folder name. A plugin may also set an optional `logo`, a path relative to the repository root such as `assets/<plugin>/logo.png`; the file must be committed so it ships in the package.

### Plugin versions

A plugin block may set an optional `version:` (semver, for example `1.0.8`). Plugins without one are unaffected. Once a plugin has a `version:`, **bump it in the same PR whenever that plugin's content changes**: any file under its `skills`/`agents` paths (except `evals/`), or the lists themselves. Use a patch bump for fixes, minor for new capability, major for breaking changes. CI runs [`check_plugin_versions.py`](./.github/scripts/check_plugin_versions.py), and you can run the same check locally with `make check-plugin-versions` (needs Python with PyYAML and a fetched `origin/master`; override the base with `BASE=<ref>`). It diffs against the base branch and fails when a version is invalid semver, goes down, or stays the same while its plugin's files change. A version bump alone, with no file changes, passes. The `@workiva/agent-skills` package version is separate and is bumped on release.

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

Skills in this repo are expected to be:
- Proven in real workflows outside this repository
- Maintained by a clear owner
- Validated with evals for any new or changed skill (some older skills do not have evals yet and should add them when changed)
- Broadly useful across teams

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

All contributions go through pull requests. Any change to a skill must include evals (docs-only and CI-only changes are exempt). Contributors may merge their own PR once CI is clean, except for sensitive paths which require `@Workiva/ai-enablement` approval; human review is otherwise optional. See [`CONTRIBUTING.md`](./CONTRIBUTING.md) for the full process, recommended CI checks, sensitive paths, and security gates.

The `merge-gate` workflow is how this repository can require other checks before merging to `master`. A repository admin requires the status check named `merge-gate` on `master` and leaves it the only repository-level required check. `Mary Infosec Review` counts only from `.github/workflows/mary-pre-check.yml` on `pull_request_target`. `REQUIRED_CHECKS`, who can edit it, and the outage bypass are documented in [`CONTRIBUTING.md`](./CONTRIBUTING.md#merge-gate).

---

## Published package contents

The `@workiva/agent-skills` npm package contains only `skills/`, `marketplace.yaml`, and this README, as set by the `files` field in [`package.json`](./package.json). Skill `evals/` directories, Python bytecode (`__pycache__/`, `*.pyc`) and maintainer instruction files (`AGENTS.md`, `CLAUDE.md` anywhere under `skills/`) stay in the repository for local development but are not published, so a skill must not ship one as a real asset. Skill runtime files such as `general-skill-creator/eval-viewer/` are published.

Run `pnpm test:pack` to build the tarball and check it. The check fails if the tarball contains an excluded path or is missing a skill listed in `marketplace.yaml`. CI runs the same check on every pull request.

---

## Governance

This repository uses **lightweight but intentional governance**:
- Domain-based ownership (advisory `CODEOWNERS` on skills, optional human review; `@Workiva/ai-enablement` approval required on sensitive paths)
- Evals required for every skill change and clean CI before self-merge
- Clear promotion criteria
- Ongoing maintenance expectations

See [`CONTRIBUTING.md`](./CONTRIBUTING.md) for contribution requirements, eval expectations, recommended CI checks, sensitive paths, security gates, ownership expectations, and removal guidance.

---

## Lifecycle

Skills typically follow this path:

Experiment (elsewhere)
→ Proven useful
→ Submitted here with evals
→ Clean CI (optional review; adding a skill to `marketplace.yaml` requires `@Workiva/ai-enablement` approval) + merged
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