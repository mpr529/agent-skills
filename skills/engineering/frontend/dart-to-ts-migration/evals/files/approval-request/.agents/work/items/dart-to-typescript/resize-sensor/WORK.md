# Convert `ResizeSensor` to TypeScript

**Family:** `dart-to-typescript`

**Directed by:** `pat-example`

## Goal

`ResizeSensor` in `example_ui` has a TypeScript implementation next to its Dart
implementation. Done means one LaunchDarkly flag, default false, selects the
full TypeScript implementation of this seam, and false still selects the full
Dart implementation. Deleting Dart and the flag checks is later work.

## Boundaries

**In scope:** the resize detection behavior of `ResizeSensor`
(`lib/src/component/resize_sensor.dart`), its public API, its consumer
`lib/src/util/rem_util.dart`, and the LaunchDarkly flag
`example-ui-resize-sensor-typescript` that selects this seam. The TypeScript
implementation lives in the pnpm package `@example/ui-ts`.

**Not in scope:** the deprecated copy in
`lib/src/component/_deprecated/resize_sensor.dart` (decision D2), deleting the
Dart implementation, deleting the flag checks, unrelated repairs, operational
rollout, and functional-test framework conversion.

## Prerequisite status

- Candidate: `lib/src/component/resize_sensor.dart` in the `example_ui` package
  (repo root `pubspec.yaml`).
- Dart modernization: complete at `3f1c2a9e8b7d6c5f4e3d2c1b0a9f8e7d6c5b4a39`
  (decisions D1 and D13).
- Source evidence: the existing `ResizeSensor` tests pass at `3f1c2a9e8` (79
  tests), and the `rem_util` tests pass (39). No browser test exists. Slice
  `browser-test` adds one (decision D3).
- Shared API or lifecycle design: resolved. No shared API is needed, because
  `ResizeSensorComponent` stays the wrapper (decision D6).

## Human completion criteria

- The approved migration plan is satisfied at the current semantic SHA recorded
  in `RUN.md`.
- Source behavior and target behavior pass with the selection flag off (full
  Dart) and on (full TypeScript). The flag defaults to false. The Dart
  implementation and the flag checks are still present. Lifecycle acceptance
  passes with no unresolved blocker.
- Final changed paths are classified and unrelated repairs remain quarantined.
- A named human records final-readiness approval for that semantic SHA.
