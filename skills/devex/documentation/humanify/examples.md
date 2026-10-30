# Humanify examples

## Em dashes, parentheticals, and plus joiners

**Before:**
> grc-evergreen — one transaction (persists, append-only history)

**After:**
> Logic within grc-evergreen is one transaction that persists with append-only history.

---

## Full sentences, no contractions, defined acronyms

**Before:**
> ADR covers auth changes. Don't merge until QA signs off → prod cutover.

**After:**
> The Architecture Decision Record covers authentication changes. Do not merge until quality assurance signs off. After sign-off, cut over to production.

**Before:**
> The AI flags PRs that skip QA.

**After:**
> AI flags pull requests that skip quality assurance (QA).

AI is the only acronym that stays as it is. Every other acronym is defined on first use.

---

## Adjective-adjective noun triplets

**Before:**
> Validate the caller-supplied record against the upstream schema.

**After:**
> Validate the record list that the caller supplies in the request. Compare it against the upstream schema.

---

## Ambiguous parentheticals

**Before:**
> Already on master (no wait): Task 4A #14811 (includeFera / includeOtherUpstreamWtt).

**After:**
> Task 4A from PR #14811 is already on master. It covers includeFera and includeOtherUpstreamWtt.

**Work items:**
- PR #14811, which covers Task 4A for includeFera and includeOtherUpstreamWtt

---

## Dense commit + task references

**Before:**
> Review this commit (64272a673dc) for the engine-only Task 15 delta (10 files in emission-factor-engine).

**After:**
> Review commit 64272a673dc. It changes 10 files in the emission factor engine. See Task 15 for the related scope.

**Work items:**
- Commit 64272a673dc, which changes 10 files in the emission factor engine
- Task 15 from an unknown source, which covers the engine-only delta

---

## Arrow flowcharts in prose

**Before:**
> Expected (PRD / ADR 0009): confirm → calculation_run → results → ledger.

**After:**
> ADR 0009 expects the system to follow this flow:
>
> 1. Confirm the input.
> 2. Run the calculation.
> 3. Produce results.
> 4. Write to the ledger.

**Work items:**
- ADR 0009, which defines the expected flow above

---

## A/B slash pairs — commit to one label

**Before:**
> Align with PRD / ADR 0009 before cutover.

**After:**
> Align with ADR 0009 before cutover.

**Before:**
> Deploy to staging / prod after sign-off.

**After:**
> Deploy to production after sign-off.

When both names must be preserved:

**Before:**
> See PRD / ADR 0009 for the calculation flow.

**After:**
> See ADR 0009 for the calculation flow. The PRD describes the same flow at a higher level.

---

## Slash pairs and dropped subjects

**Before:**
> Scope: auth/token refresh + session TTL; downstream consumers unaffected.

**After:**
> This work covers authentication token refresh and session TTL changes. Downstream consumers are not affected.

---

## Sequencing-focused document

**Before:**
> Phase 1: schema migration → backfill → cutover (JIRA-4401). Phase 2: API v2 (blocked on #882).

**After:**
> *This document describes work item sequencing.*
>
> ## Work items
>
> - JIRA-4401, which covers Phase 1 with schema migration, backfill, and cutover
> - PR #882, which blocks Phase 2 API v2
>
> ## Sequence
>
> **Phase 1**
> 1. Run the schema migration.
> 2. Backfill existing data.
> 3. Cut over to the new schema.
>
> **Phase 2**
> 1. Ship API v2 after PR #882 merges.
