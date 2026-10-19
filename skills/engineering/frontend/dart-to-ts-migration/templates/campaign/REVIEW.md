---
schema_version: 2
plan_digest: <64-character digest of MIGRATION.md>
review_round: 1
outcome: changes-needed
reviewed_at: <YYYY-MM-DD>
---

# Plan review: `<candidate>`

What an independent reviewer found in `MIGRATION.md` before a human was asked to
approve it. A human still decides. This record exists so that decision is
informed.

`plan_digest` ties this review to the plan it read. Any change to the plan body
or the modernization baseline changes the digest and makes this review stale.
Approving a plan does not, because the digest ignores the approval fields.

`outcome` is one of:

- `pass` — nothing open. The plan is ready for a human.
- `changes-needed` — at least one finding is open. Repair it, then review again.
- `blocked` — a decision only a human can make. Do not spend more rounds on it.

## Summary

`<two to four plain sentences: what was reviewed, what was found, and what it
means for approval. Write this for someone who has never run a campaign.>`

## Findings

Number findings `F1`, `F2`, and so on. Severity is `blocker` (the plan cannot go
to a human), `should-fix` (the plan would mislead implementation), or `note`
(advisory). Status is `open`, `resolved`, or `overridden`.

A finding may be overridden only by a named human, with a reason, recorded on
the finding itself. The approval script writes this when a human passes
`--override`.

### F1 — blocker — `<what is wrong, in a few words>`

- **Where:** `<file and section, or table row>`
- **Evidence:** `<what proves it, quoted or cited>`
- **Repair:** `<the concrete change that fixes it>`
- **Status:** open

### F2 — note — `<what is worth knowing>`

- **Where:** `<file and section>`
- **Evidence:** `<what proves it>`
- **Repair:** `<what could be done, if anything>`
- **Status:** overridden
- **Override:** `<name>`, `<YYYY-MM-DD>` - `<why this is acceptable>`

## Checked

- `<what was inspected: which files, which sections, which commands sampled>`
