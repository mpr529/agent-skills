# agent-skills

The Engineering domain's governed repository of reusable AI agent skills. Skills developed here are owned by the engineering community and follow the agentskills.io SKILL.md spec. Skills promoted to the promoted/ folder are automatically packaged as plugins and distributed through the Workiva AI Marketplace.

## Purpose

This repository defines the **standard, endorsed way of working with AI agents** at Workiva.

---

## Installing skills

Skills live in **nested folders** under [`skills/`](./skills) (by domain, team, and topic). **There is no supported command to install the entire repository at once.** You choose how much to pull in:

- **A domain or topic folder** — installs every skill under that path (for example, all frontend skills under `skills/engineering/frontend`).
- **A single skill folder** — installs only that skill (a leaf directory containing `SKILL.md` or `skill.md`).

Example — install all skills under `skills/engineering/frontend`:

```sh
pnpx skills install https://github.com/Workiva/agent-skills/tree/master/skills/engineering/frontend
```

Promoted frontend skills (for example, `add-analytics`) live under `skills/promoted/frontend/` instead.

Example — install just the `add-analytics` skill (GitHub tree URL or repo shorthand):

```sh
pnpx skills install https://github.com/Workiva/agent-skills/tree/master/skills/promoted/frontend/add-analytics
```

```sh
pnpx skills add workiva/agent-skills/skills/promoted/frontend/add-analytics
```

Browse the [`skills/`](./skills) tree to pick a folder or a specific skill path.

---

## Publishing to the AI Marketplace

When a semver tag is pushed (for example `1.2.3`), CI packages `@workiva/agent-skills` and publishes it to Artifactory. The published tarball is intended for direct consumption by the AI Marketplace without additional filtering.

**Included in published packages:**

- `marketplace.yaml` — plugin and skill manifest for marketplace ingestion
- `skills/` — skill content (`SKILL.md`, references, scripts, and other distributable assets)
- `README.md`

**Excluded from published packages** (via `package.json` `files` and `skills/.npmignore`; these remain in the repository for local development):

- `evals/` directories and evaluation fixtures under any skill
- Ephemeral `*-workspace/` directories created by skill-creator eval runs
- Repository CI, contribution docs, and other non-distribution paths (for example `.github/`, `docs/`, `CONTRIBUTING.md`)

Run `pnpm verify:package` locally to confirm the pack output before tagging a release.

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