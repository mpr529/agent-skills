# ADR-XXXX: Internal Agent Skills Repository Structure

## Status
Proposed

## Date
2026-04-10

## Context

Our engineering organization is investing in AI-assisted workflows through agent-based tooling. As teams begin building and sharing **agent skills** — discrete, reusable units of AI-driven capability — we need a consistent, discoverable, and governable home for them.

Without a shared structure, skills risk being duplicated across teams, diverging from best practices, or becoming orphaned as ownership shifts. We need a canonical repository that:

- Contains **only** skills that reflect organizational best practices and golden paths
- Reflects the shape of our engineering organization
- Scales across disciplines (frontend, platform, data, security, etc.)
- Supports clear ownership and contribution governance
- Enables reuse through shared primitives

This repository is intentionally **not** a general-purpose skills marketplace. Inclusion is a signal of organizational endorsement. Skills that are experimental, team-specific, or not yet vetted belong in team-owned repositories until they are ready for promotion here.

We evaluated [Vercel Labs' `skills` framework](https://github.com/vercel-labs/skills) as the management layer for this repository, and it will serve as the foundation for skill registration, invocation, and lifecycle management.

---

## Decision

We will establish a single internal repository — `skills` — structured around **organizational topology** (disciplines and teams). Skills will be organized into a two-to-three level folder hierarchy, with a shared primitives layer for cross-cutting concerns.

### Example Folder Hierarchy

```
skills/
│
├── engineering/
│   ├── frontend/
│   │   ├── analytics/
│   ├── backend/
│   │   ├── logging
│   ├── fullstack/
│   │   └── monorepo-workflows/
│   ├── mobile/
│   │   └── cross-platform/
│   └── embedded-systems/
│
├── platform/
│   ├── infrastructure-as-code/
│   │   ├── terraform/
│   ├── cloud-providers/
│   │   └── aws/
│   ├── kubernetes/
│   │   ├── helm-charts/
│   ├── networking/
│   │   ├── service-mesh/
│   └── observability/
│       └── alerting/
│
├── devex/
│   ├── ci-cd/
│   │   └── github-actions/
│   ├── local-development/
│   │   └── dev-containers/
│   ├── code-review/
│   │   └── review-checklist/
│   └── documentation/
│       └── adr-authoring/
│
├── security/
│   ├── sast/
│   ├── dependency-scanning/
│   ├── secrets-detection/
│   ├── threat-modeling/
│   ├── iam-policy-authoring/
│   ├── pen-test-support/
│   └── compliance/
│       ├── soc2/
│       ├── hipaa/
│       └── gdpr/
│
├── product/
│   ├── requirements/
│   │   ├── prd-drafting/
│   │   ├── user-story-generation/
│   │   └── acceptance-criteria/
│   ├── roadmapping/
│   │   ├── prioritization/
│   │   └── dependency-mapping/
│   └── analytics/
│       ├── funnel-analysis/
│       └── kpi-definition/
│
├── quality/
│   ├── test-generation/
│   │   ├── unit/
│   │   ├── integration/
│   │   ├── e2e/
│   │   └── contract/
│   ├── test-planning/
│   ├── performance-testing/
│   │   ├── load/
│   │   └── chaos/
│   └── qa-reporting/
│
├── sre/
│   ├── incident-management/
│   │   ├── runbook-generation/
│   │   ├── postmortem-authoring/
│   │   └── on-call-briefing/
│   ├── slo-sla/
│   │   ├── slo-definition/
│   │   └── error-budget-reporting/
│   └── capacity-planning/
│
├── support/
│   ├── ticket-triage/
│   ├── runbook-lookup/
│   ├── escalation-drafting/
│   └── cve-remediation/
│
└── _shared/
    ├── prompt-primitives/
    ├── context-loaders/
    ├── output-formatters/
    ├── tool-connectors/
    │   ├── github/
    │   ├── jira/
    │   ├── slack/
    │   └── datadog/
    └── guardrails/
        ├── hallucination-mitigation/
        ├── sensitive-data-handling/
        └── human-in-the-loop/
```

### Key Structural Principles

**Org topology over technology.** Top-level folders map to recognizable teams and disciplines. This makes ownership intuitive, contribution straightforward, and governance tractable.

**`quality/` is org-wide, not nested under `engineering/`.** Test generation and QA practices span every discipline. Elevating quality to a top-level folder signals shared ownership and avoids duplication.

**`sre/` is separated from `platform/`.** Platform builds and operates infrastructure; SRE responds to and learns from failure. Their skills are distinct in nature — SRE skills tend to be procedural, time-sensitive, and incident-oriented.

**`_shared/` as the composition layer.** Cross-cutting primitives (prompt templates, context loaders, tool connectors, guardrails) live here so individual skills can compose rather than duplicate them. The `_` prefix keeps it pinned at the top of sorted directory listings and signals its foundational role.

### Skill Format Standard

Every skill is a single `SKILL.md` file following the [Agent Skills specification](https://agentskills.io). The spec requires only `name` and `description` in YAML frontmatter, with instructions in the Markdown body.

We extend the frontmatter with additional internal fields. Unknown fields are ignored by the Vercel Labs CLI but can be consumed by internal tooling:

```yaml
---
# Required by spec
name: string               # Unique identifier, lowercase with hyphens
description: string        # What the skill does and when to use it

# Internal extensions
version: string            # Semver
owner: string              # Team or individual GitHub handle
---
```

### Contribution Model

A `CODEOWNERS` file at the root mirrors the folder hierarchy, assigning each top-level domain to the corresponding team. The `_shared/` folder requires approval from at least two #ai-ambassadors-engineering members given its cross-cutting impact. 

---

## Alternatives Considered

**Flat, tag-based organization.** A single flat folder with rich metadata tags was considered for maximum flexibility. Rejected because discoverability degrades without folder structure, and flat repos tend toward entropy without enforced ownership boundaries.

**Technology-first hierarchy (e.g., `/python`, `/typescript`, `/terraform`).** Organizing by language or stack mirrors how libraries are often structured. Rejected because it fragments skills that serve the same team across multiple locations and obscures organizational ownership.

**One repo per team.** Each team maintains their own skills repo. Rejected because it eliminates cross-team discovery, makes shared primitives difficult to govern, and creates inconsistent standards across the organization.

---

## Consequences

**Positive**
- Inclusion in the repository is itself a meaningful signal of quality and endorsement — no secondary tagging or tiering required
- Clear ownership and contribution paths for all engineering disciplines
- Shared primitives reduce duplication and encourage composition
- Consistent manifest schema enables automated discovery and tooling
- Keeps experimental or team-specific skills out of the canonical registry, reducing noise

**Negative / Trade-offs**
- The repository may grow slowly at first while teams work to meet the bar for inclusion; empty folders should be avoided — folders should only be created when a skill is ready to land
- A single monorepo for endorsed skills may become a coordination bottleneck at very large scale; a federated model should be revisited if the repo exceeds ~200 skills

---

## Open Questions

- [ ] What evidence of real-world use is required before a skill can be promoted to this registry?
- [ ] How will deprecated skills be handled — archived folder, status field in `skill.yaml`, or deleted?
- [ ] Should team-owned skill repos follow a common structure to ease future promotion into this registry?