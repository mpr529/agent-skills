# Convert `<candidate>` to TypeScript

**Family:** `dart-to-typescript`

**Directed by:** `<GitHub handle of the person who started this campaign>`

## Goal

`<durable observable migration goal. Done means one LaunchDarkly flag, default false, selects the full TypeScript implementation of this seam, and false still selects the full Dart implementation. Deleting Dart and the flag checks is later work.>`

## Boundaries

**In scope:** `<candidate-owned behavior, target owner, consumers, and the
LaunchDarkly flag that selects this seam>`

**Not in scope:** `<material exclusions, including deleting the Dart
implementation, deleting the flag checks, unrelated repairs, and
functional-test framework conversion>`

## Prerequisite status

- Candidate: `<Dart package path>`
- Dart modernization: `<complete at exact SHA, or named blocker>`
- Source evidence: `<location, quality, and known gaps in Dart unit,
  integration, and application-oracle coverage>`
- Shared API or lifecycle design: `<resolved, or named blocker>`

## Human completion criteria

- The approved migration plan is satisfied at the current semantic SHA recorded
  in `RUN.md`.
- Source behavior and target behavior pass with the selection flag off (full
  Dart) and on (full TypeScript). The flag defaults to false. The Dart
  implementation and the flag checks are still present. Lifecycle acceptance
  passes with no unresolved blocker.
- Final changed paths are classified and unrelated repairs remain quarantined.
- A named human records final-readiness approval for that semantic SHA.
