---
schema_version: 2
phase: awaiting-plan-approval
branch: integration/dart-to-ts/resize-sensor
current_slice: source-contract
result: NEEDS_HUMAN
attempt: 1
last_verified_sha: none
gates:
  plan: pending
  final: pending
---

# Run: `ResizeSensor`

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

The plan is reviewed and ready for pat-example to approve. No TypeScript work
has started.

## Next action

- Ask pat-example to approve the plan before TypeScript work starts.

## Blockers

- None.

## Evidence

- Existing `ResizeSensor` tests at `3f1c2a9e8`: 79 passed under DDC. `rem_util`: 39 passed.
- `REVIEW.md` round 2, outcome `pass`.
- `validate_dart_to_ts_campaign.py`: valid. `check_campaign_contract.py`: every check passes.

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

- pat-example answered D1 to D5 with the recommendations, 2026-11-17.
- pat-example kept the cleanup commit after review finding F1 (D13), 2026-11-17.
- Plan review round 2 resolved the four repairable findings.
