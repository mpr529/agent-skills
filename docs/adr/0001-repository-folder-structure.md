# ADR-0001: Internal Agent Skills Repository Structure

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

This repository is intentionally **not** a general-purpose skills marketplace. Inclusion is a signal of organizational endorsement. Skills that are experimental, team-specific, or not yet vetted belong in team-owned repositories until they are ready for promotion here.

We evaluated [Vercel Labs' `skills` framework](https://github.com/vercel-labs/skills) as the management layer for this repository, and it will serve as the foundation for skill registration, invocation, and lifecycle management.

---

## Decision

We will establish a single internal repository — `skills` — structured around **organizational topology** (disciplines and teams). Skills will be organized into a two-to-three level folder hierarchy.

### Example Folder Hierarchy

```
skills/
├── engineering/
│   ├── frontend/
│   └── backend/
├── platform/
│   ├── infrastructure-as-code/
│   └── observability/
├── devex/
│   ├── ci-cd/
│   └── documentation/
│       └── adr-authoring/
├── security/
│   ├── dependency-scanning/
│   └── compliance/
└── quality/
    ├── test-generation/
    └── performance-testing/
```

### Key Structural Principles

**Org topology over technology.** Top-level folders map to recognizable teams and disciplines. This makes ownership intuitive, contribution straightforward, and governance tractable.

**Use depth intentionally.** Prefer two levels (`domain/capability`) by default, and add a third level only when it improves discoverability for multiple related skills (for example, `devex/documentation/adr-authoring` and `devex/documentation/api-guidelines`).

**`quality/` is org-wide, not nested under `engineering/`.** Test generation and QA practices span every discipline. Elevating quality to a top-level folder signals shared ownership and avoids duplication.

### Skill Format Standard

Every skill is a single `SKILL.md` file following the [Agent Skills specification](https://agentskills.io). The spec requires only `name` and `description` in YAML frontmatter, with instructions in the Markdown body.

We extend the frontmatter with additional internal fields. Unknown fields are ignored by the Vercel Labs CLI but can be consumed by internal tooling:

```yaml
---
# Required by spec
name: string               # Unique identifier, lowercase with hyphens
description: string        # What the skill does and when to use it

# Internal extensions
version: string            # skill release version (e.g., "1.0.0")
owner: string              # Team or individual GitHub handle
---
```

### Contribution Model

A `CODEOWNERS` file at the root mirrors the folder hierarchy, assigning each top-level domain to the corresponding team.

---

## Alternatives Considered

**Flat, tag-based organization.** A single flat folder with rich metadata tags was considered for maximum flexibility. Rejected because discoverability degrades without folder structure, and flat repos tend toward entropy without enforced ownership boundaries.

**Technology-first hierarchy (e.g., `/python`, `/typescript`, `/terraform`).** Organizing by language or stack mirrors how libraries are often structured. Rejected because it fragments skills that serve the same team across multiple locations and obscures organizational ownership.

**One repo per team.** Each team maintains their own skills repo. Rejected because it eliminates cross-team discovery and creates inconsistent standards across the organization.

---

## Consequences

**Positive**
- Inclusion in the repository is itself a meaningful signal of quality and endorsement — no secondary tagging or tiering required
- Clear ownership and contribution paths for all engineering disciplines
- Consistent manifest schema enables automated discovery and tooling
- Keeps experimental or team-specific skills out of the canonical registry, reducing noise

**Negative / Trade-offs**
- The repository may grow slowly at first while teams work to meet the bar for inclusion; empty folders should be avoided — folders should only be created when a skill is ready to land
- A single monorepo for endorsed skills may become a coordination bottleneck at very large scale; a federated model should be revisited if the repo exceeds ~200 skills
- `pnpx skills` (the package runner command used to install skills) currently does not support targeted installation from nested folder paths, so users must install broader paths (for example, `devex/` instead of `devex/documentation/adr-authoring`) until tooling support improves

---

## Open Questions

- [ ] What evidence of real-world use is required before a skill can be promoted to this registry?
- [ ] How will deprecated skills be handled — archived folder, status field in `skill.yaml`, or deleted?
- [ ] Should team-owned skill repos follow a common structure to ease future promotion into this registry?
- [ ] How and when will we track and adopt `pnpx skills` support for targeted nested-folder installation?
