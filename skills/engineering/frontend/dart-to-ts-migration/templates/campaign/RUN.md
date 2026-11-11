---
schema_version: 2
phase: planning
branch: integration/dart-to-ts/<candidate>
current_slice: source-contract
result: PROGRESSED
attempt: 1
last_verified_sha: none
gates:
  plan: pending
  final: pending
---

# Run: `<candidate>`

This is current state, not a plan or diagnosis log. Rewrite it when state
changes. Keep exactly one next action, at most five evidence pointers, and at
most three recent resolutions.

`branch` is the branch this campaign owns. A resumed session switches to it
before it reads or writes campaign state. Update it whenever the campaign moves
to a new branch.

`last_verified_sha` is the current semantic SHA: the exact commit whose code,
configuration, WORK, and MIGRATION bytes were reviewed and accepted. Later
commits may change only this `RUN.md`. Evidence pointers name that semantic SHA,
not necessarily `HEAD`.

## Current state

`<one plain-language sentence describing what is true now>`

## Next action

- `<one imperative, bounded outcome; use None. only for COMPLETE>`

## Blockers

- None.

## Evidence

- `<durable code, test, artifact, or review pointer; include exact SHA when
  acceptance or review begins>`

## Final approval

- Identity: pending
- Date: pending
- Decision: pending
- Approved SHA: pending

Keep all four values `pending` while `gates.final` is pending. At COMPLETE,
record a real identity/date, `approved`, and `last_verified_sha`. Green checks
and agent review are evidence, not final approval. Later semantic or dirty
changes outside this `RUN.md` invalidate the recorded evidence.

## Recent resolutions

- None.
