---
name: akf-architecture-assessment
description: >-
  Produces an AKF Partners-style architecture assessment and improvement plan
  for a Workiva repository. Investigates workiva.yml, integration tests,
  architectural tests, docs, and Workiva Technology Standards; evaluates
  anti-patterns, scalability, reliability, KISS, libraries-vs-services,
  distributed transactions, standards adherence, and graceful shutdown. Use when
  the user asks for an AKF architecture review, architecture assessment,
  architecture improvement plan, or scalability/reliability audit of a project.
disable-model-invocation: true
metadata:
  owner: macleodbroad-wf
  version: "1.0.0"
---

# AKF Architecture Assessment

Produce a consulting-grade architecture assessment and prioritized improvement
plan for the target repository, written as if by AKF Partners on behalf of
Workiva.

## User prompt

Use this prompt verbatim when starting an assessment (substitute the project
name as needed):

```
As a software architecture consultant working for AKF Partners (https://akfpartners.com/ ) on behalf of Workiva, I've been asked to evaluate the architecture of this project.

Here are some resources:

1. The infrastructure for this project is described in workiva.yml.
2. The integration tests describe much of the workflows
3. There are architectural tests
4. There is Documentation in the docs directory
5. Workiva has a list of technology standards nested under https://wiki.atl.workiva.net/spaces/ARCH/pages/361893025/Technology+Standards+Report?src=contextnavpagetreemode (use the atlassian or confluence mcp tool if necessary)

I want to focus on:
1. Anti-patterns
2. Scalability
3. Reliability
4. Keeping it simple
5. Prefferring libraries to services to improve availability
6. Paying special attention to distributed transactions and data consistency
7. Adherence to technical standards and quality
8. Graceful shutdowns to ensure we avoid data loss or hanging resources

Can you write up a plan worthy of an AKF consultant for improving the architecture of this project?
```

## Workflow

### Step 1 — Discover the codebase

Before writing, gather evidence from the target repo:

| Source | What to extract |
|--------|-----------------|
| `workiva.yml` | Deployments, replicas, autoscaling, SLOs, databases, messaging, volumes, shutdown hooks |
| Integration tests | End-to-end workflows, external dependencies, failure modes |
| Architectural tests | Layer rules, module boundaries, enforced constraints (e.g. ArchUnit) |
| `doc/` / `docs/` | ADRs, service design docs, architectural philosophies, C4 diagrams |
| Source tree | Module layout, god-classes, cross-DB writes, background jobs, shutdown hooks |
| Technology Standards | Retrieve relevant standards via Confluence MCP (see below) |

Use semantic search and targeted reads. Cite specific file paths and symbols
as evidence — never assert risks without a source.

### Step 2 — Retrieve Workiva Technology Standards

Use the `user-atlassian` MCP server:

1. `confluence_search_pages` with CQL targeting the Technology Standards Report
   page or individual standards referenced from it.
2. Retrieve standards most relevant to the findings (typical candidates:
   **Platform Service Availability**, **Messaging Guidance**, **Object
   Storage: Use blob-storage**).
3. Flag items that require team confirmation as **`[Verify vs. standard]`**
   rather than asserting compliance.

Start page:
`https://wiki.atl.workiva.net/spaces/ARCH/pages/361893025/Technology+Standards+Report`

### Step 3 — Apply AKF lenses

Evaluate through:

- **Scale Cube** (X clone/replicate, Y split by function, Z split by tenant)
- **AKF Architectural Principles** (scale out not up, fault isolation/swim
  lanes, async over sync, design to be disabled/monitored/rolled back, prefer
  mature commodity tech, KISS)
- **Availability math of dependencies** (synchronous chains multiply failure
  probability)

Balance critique with strengths. A good system gets a plan to *sharpen*, not
rescue.

### Step 4 — Write the deliverable

Write the assessment to `doc/architecture/akf-assessment.md` (or
`docs/architecture/akf-assessment.md` if that is where the repo keeps
architecture docs). Link it from the repo's architecture docs index if one
exists.

If the user wants a PR, open a **draft** PR with documentation only — no code
or config changes unless explicitly requested.

## Report structure (required headings)

Use this structure consistently. Section numbers and titles must match.

```markdown
# [Project Name] — Architecture Assessment & Improvement Plan

**Prepared by:** AKF Partners (architecture consulting) for Workiva
**Engagement scope:** `[repo/service name]`
**Date:** [YYYY-MM-DD]
**Status:** Draft for review

> **Methodology.** [AKF Scale Cube, AKF Architectural Principles, availability
> math of dependencies. List evidence sources reviewed.]
>
> **Standards.** [Which Workiva Technology Standards were retrieved; note the
> report is a dynamic index. Flag `[Verify vs. standard]` items.]

---

## 1. Executive Summary

[One-page overview: overall health, top 3–5 risk themes, headline
recommendation. Include a mermaid diagram contrasting strengths vs. hardening
targets when helpful.]

---

## 2. What's Working Well (keep / reinforce)

[Bullet list of AKF-aligned strengths with brief evidence. Acknowledge what
should NOT be changed (e.g. in-process modular monolith, existing governance).]

---

## 3. Findings & Recommendations

Severity: 🔴 high (address this program) · 🟡 medium (plan it) · 🟢 low / hygiene.

### 3.1 Anti-Patterns

[Numbered findings table: # | Finding | Sev | Evidence. Follow with
recommendations tied to finding IDs (AP-1, AP-2, …).]

### 3.2 Scalability — AKF Scale Cube

[Scale Cube table (X/Y/Z: Today | Gap). Specific recommendations with severity.]

### 3.3 Reliability & Availability — the dependency multiplier

[Synchronous dependency chains, Rule of Three, pool exhaustion, circuit
breakers, SLO budget.]

### 3.4 Keep It Simple (KISS)

[Complexity debt: god-classes, unfinished migrations, doc drift, blast radius.]

### 3.5 Prefer Libraries to Services (availability through fewer network hops)

[What is already in-process vs. what synchronous external calls remain.
Caution on coupling/staleness trade-offs.]

### 3.6 Distributed Transactions & Data Consistency *(priority focus)*

[Strengths to keep (no 2PC, outbox, idempotent projections). Risks: multi-DB
writes, dual-write publishing, soft references, job idempotency.]

### 3.7 Graceful Shutdown *(priority focus — avoid data loss / hanging resources)*

[preStop, terminationGracePeriodSeconds, Spring shutdown phase, JobRunr drain,
executor lifecycle. Distinguish data loss vs. dropped in-flight requests vs.
double-effects.]

### 3.8 Adherence to Technical Standards

[Standards compliance table: Standard | Status | Notes. Use ✅ / 🟡 / ⚠️.]

---

## 4. Prioritized Roadmap

Sequenced for dependency order and risk-burn-down. Effort = rough engineering
size (S/M/L/XL).

### Horizon 1 — Now (0–4 weeks): [theme]
### Horizon 2 — Next (1–3 months): [theme]
### Horizon 3 — Later (3–9 months): [theme]

---

## 5. Metrics to Govern the Program (define targets, then track)

[Bullets grouped by theme: consistency, shutdown safety, scale, availability
budget, simplicity.]

---

## 6. Open Questions / To Validate

[Items needing team input; prefix standards gaps with `[Verify vs. standard]`.]

---

## 7. Suggested Follow-up ADRs

[Numbered list of decision records warranted by the recommendations, with
cross-references to sections/roadmap items.]

---

### Appendix A — Sources reviewed

[Bulleted inventory of files, ADRs, tests, standards pages, and key
implementation evidence consulted.]
```

## Quality bar

- **Evidence-backed:** every 🔴/🟡 finding cites a file path or config key.
- **Balanced:** start from strengths; recommendations sharpen a sound design.
- **Actionable:** roadmap items are sequenced with effort estimates and
  dependencies; cross-reference finding IDs.
- **Honest uncertainty:** use `[Verify vs. standard]` and Open Questions
  instead of guessing criticality tiers or compliance.
- **Consulting tone:** precise, direct, no filler. Tables and mermaid diagrams
  where they clarify multi-theme summaries.
- **No drive-by refactors:** the default deliverable is documentation only.

## Reference example

See [grc-evergreen PR #10249](https://github.com/Workiva/grc-evergreen/pull/10249)
for a complete example of structure, depth, and tone.
