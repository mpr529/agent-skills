---
schema_version: 2
plan_digest: 6555b1d1fd46831c10a0dfdfb8088bc8f733dcc10c6ece3223f6dba111526c48
review_round: 2
outcome: pass
reviewed_at: 2026-11-17
---

# Plan review: `ResizeSensor`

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

This review read the draft plan for converting `ResizeSensor` twice. Round 1
found one question for a person and four repairs. pat-example answered the
question (decision D13): the cleanup commit stays, and moving off `dart:html` is
separate work for the whole package. Round 2 checked every repair and found
nothing new. One advisory note remains. It does not block approval.

## Findings

Number findings `F1`, `F2`, and so on. Severity is `blocker` (the plan cannot go
to a human), `should-fix` (the plan would mislead implementation), or `note`
(advisory). Status is `open`, `resolved`, or `overridden`.

A finding may be overridden only by a named human, with a reason, recorded on
the finding itself. The approval script writes this when a human passes
`--override`.

### F1 — blocker — The cleanup answer was given without the analyzer's evidence

- **Where:** `DECISIONS.md` D1, and `MIGRATION.md` front matter `modernization_baseline_sha`
- **Evidence:** `dart analyze lib/src/component/resize_sensor.dart lib/src/util/rem_util.dart` reports that `dart:html` is deprecated, at `resize_sensor.dart:19` and `rem_util.dart:20`. D1 did not mention it.
- **Repair:** Ask pat-example whether the cleanup must also move these files off `dart:html`, as a `review blocked` stop-the-line decision.
- **Status:** resolved
- **Resolution:** Resolved in round 2. pat-example answered D13 on 2026-11-17: keep `3f1c2a9e8`.

### F2 — should-fix — The resize-detection test count is wrong

- **Where:** `MIGRATION.md`, Source behavior and API dispositions, row `RS-02`
- **Evidence:** The DDC log lists 28 "detects when the bounding rect ..." tests. The row said 20.
- **Repair:** Change the count to 28.
- **Status:** resolved
- **Resolution:** Resolved in round 2. Row `RS-02` says 28.

### F3 — should-fix — Four assumptions do not say why they were not asked

- **Where:** `DECISIONS.md` D7, D9, D11, D12, field Recommendation
- **Evidence:** Each gives evidence but no reason it was not asked. The planning playbook requires both.
- **Repair:** Add one sentence to each that says what changes if the guess is wrong.
- **Status:** resolved
- **Resolution:** Resolved in round 2. Each now says what changes if it is wrong.

### F4 — should-fix — The unmount case has no lifecycle row

- **Where:** `MIGRATION.md` Lifecycle ownership
- **Evidence:** `RS-06` requires that unmount stops all work. The table listed no disposer for the animation frame.
- **Repair:** Add a row for the animation frame, with `cancelAnimationFrame` as its disposer.
- **Status:** resolved
- **Resolution:** Resolved in round 2. The table has the row.

### F5 — should-fix — The flag key is not in the browser test's routing

- **Where:** `MIGRATION.md` Frozen application-oracle cases, row `BT-01`
- **Evidence:** The row did not say how the browser test turns the flag on.
- **Repair:** Name both routing variants in the row.
- **Status:** resolved
- **Resolution:** Resolved in round 2. The row names flag off and flag on.

### F6 — note — With the flag on, Dart still filters props

- **Where:** `MIGRATION.md` Target decisions, "Ownership and boundary"
- **Evidence:** D10 keeps prop filtering in the Dart wrapper. A strict reading of "true runs the full TypeScript implementation" could object.
- **Repair:** None needed. List D10 with the costliest assumptions in the approval request.
- **Status:** open

## Checked

- Read `WORK.md`, `MIGRATION.md`, `DECISIONS.md` (with `git log -p`), the contract, and `doc/wrapping_js_components.md`.
- Counted questions: D2, D4, and D5 count (3 of 10). D1, D3, and D13 are stop-the-line. No `Raised by`.
- Ran `git merge-base --is-ancestor 3f1c2a9e8b7d6c5f4e3d2c1b0a9f8e7d6c5b4a39 HEAD`: ancestor.
- Ran `dart analyze` on the candidate and `rem_util.dart`: exit 0, with the `dart:html` deprecation notices (F1).
- Round 2 (reread): read the diff since round 1 for `MIGRATION.md` and `DECISIONS.md`, and rechecked F1 to F6.
