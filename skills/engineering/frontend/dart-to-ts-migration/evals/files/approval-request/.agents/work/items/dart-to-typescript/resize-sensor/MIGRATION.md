---
schema_version: 2
plan_revision: 0
plan_status: draft
modernization_baseline_sha: 3f1c2a9e8b7d6c5f4e3d2c1b0a9f8e7d6c5b4a39
approval:
  identity: pending
  date: pending
---

# Migration: `ResizeSensor`

## Plan at a glance

- **Outcome:** `ResizeSensor` from `package:example_ui/components.dart` has a TypeScript implementation next to its Dart implementation, and both pass the same frozen cases. Done means one LaunchDarkly flag, default false, selects the full TypeScript implementation of this seam. False still selects the full Dart implementation.
- **Source:** `lib/src/component/resize_sensor.dart` in the `example_ui` package. Real consumers: `lib/src/util/rem_util.dart` in this repo, and apps that import `package:example_ui/components.dart`.
- **Target:** the pnpm package `@example/ui-ts` in `packages/ui_ts` (D8), built into `lib/js/ui_ts.js` (D5, D9). The surviving seam is the Dart `ResizeSensor` factory and the `ResizeSensorComponent` wrapper (D6).
- **Strategy:** LaunchDarkly flag `example-ui-resize-sensor-typescript`, default `false`. False runs the full Dart implementation. True runs the full TypeScript implementation. One flag for this seam, not one per slice. Do not delete Dart or the flag checks in this campaign.
- **Authority:** [`WORK.md`](WORK.md)

Drafts use `plan_revision: 0` and do not count as approved predecessors. The
first approved byte set establishes revision `1`; every later new approved byte
set establishes exactly the previous approved revision plus one. Git history
freezes the bytes established by each approved revision.

## Guidance

The documents this plan was built on, the commit each one was read at, and its
role. Write `None configured.` instead of a table when the contract lists no
documents.

| Document | Read at SHA | Role |
|---|---|---|
| `doc/wrapping_js_components.md` | `3f1c2a9e8` | architecture |

**Reconciled against campaign rules:** 2026-11-17. No guidance document is
configured. The architecture document requires a JavaScript component to sit on
`window` under a namespace, and every consuming app to load its script. That
does not conflict with a campaign rule.

## Boundaries

**In scope:** the resize detection behavior of `ResizeSensor`
(`lib/src/component/resize_sensor.dart`) and its public API: `ResizeSensor`,
`ResizeSensorProps`, `ResizeSensorComponent`, and `ResizeSensorEvent`. Its
consumer `lib/src/util/rem_util.dart`. The flag
`example-ui-resize-sensor-typescript` and how Dart reads it (D4). The TypeScript
package, the built file, and their CI checks (D5, D8, D9). One new parity test
file, `test/component/resize_sensor_parity_test.dart` (D7). One browser test of
a demo page (D3).

**Not in scope:** the deprecated copy in
`lib/src/component/_deprecated/resize_sensor.dart` (D2). It stays Dart with the
flag on or off. The existing `ResizeSensor` test files stay unchanged (D7).
Always out of scope: deleting the Dart implementation, deleting the flag checks
in TypeScript and in the functional tests, unrelated repairs, operational
rollout, and Playwright/framework conversion.

## Source behavior and API dispositions

Dart proof ran at `3f1c2a9e8`. "DDC" is
`dart run build_runner test -- -p chrome test/component_test.dart --plain-name ResizeSensor`
(79 passed).

| Case / surface | Observable source behavior | Dart proof | Disposition / target proof |
|---|---|---|---|
| `RS-01` default styles | Outer element is `position: relative`, `width: 100%`, `height: 100%` | "should render with the correct styles by default", DDC | keep. Parity file, flag off and on |
| `RS-02` detects resizes | `onResize` fires when the outer element grows or shrinks in width or height | "detects when the bounding rect ..." (28 tests), DDC | keep. Parity file, flag off and on. `BT-01` |
| `RS-03` event values | `onResize` reports new and previous width and height in whole pixels | "passes the correct event args on resize", DDC | keep. Parity file, flag off and on |
| `RS-04` reset through the ref | `forceResetDetachedSensor()` on a `ResizeSensorComponent` ref resets the sensor | "provides a `forceResetDetachedSensor` method", DDC | keep (D6). Parity file, flag off and on |
| `RS-05` prop forwarding | Class names merge, and unconsumed DOM props reach the outer element | `commonComponentTests`, DDC | keep (D10). Parity file checks the DOM, flag off and on |
| `RS-06` unmount stops all work | Unmounting before the first animation frame calls no callback and throws nothing | none today. Written in slice `judge`, proven on untouched Dart first | keep. Parity file, flag off and on |
| `RS-07` font-size changes | `onRemChange` fires once per real root font-size change | `test/util_test.dart --plain-name rem_util` (39 passed) | keep. Same tests, flag off and on |
| Deprecated `ResizeSensor` | The copy that `lib/example_ui.dart` exports | `_deprecated/resize_sensor_test.dart` | keep unchanged, out of scope (D2) |

Run every applicable case against untouched Dart before target implementation.
If a shared oracle is used, it means one committed corpus consumed by both Dart
and TypeScript with exact case-ID reconciliation. Two independently maintained
native expectation sets are **paired-native**, not shared-oracle. A shared
corpus is strongly recommended only when it is the clearest judge.

The judge is **shared-oracle**: one committed corpus,
`test/component/resize_sensor_parity_test.dart`, with one test per case ID. It
runs both implementations through the public Dart API, in one group per flag
state (D7). Slice `judge` proves it on untouched Dart, flag off, before any
TypeScript exists.

### Frozen application-oracle cases

| Case ID | Exact existing command | Routing variants | Audit result |
|---|---|---|---|
| `BT-01` | none today. Slice `browser-test` adds `pnpm -F @example/ui-ts run test:browser` (D3) | `flag-off (full Dart) / flag-on (full TypeScript)` | gap: no browser test exists. D3 chose to add one before target work |

## Target decisions

The flag key is `example-ui-resize-sensor-typescript`. It defaults to false, and
a missing flag is false. False runs the full Dart implementation of this seam,
and true runs the full TypeScript implementation. This campaign does not delete
Dart or the flag checks.

**Ownership and boundary.** `ResizeSensorComponent` stays the Dart wrapper in
both flag states (D6). With the flag on, it renders the TypeScript component
from `window.ExampleUiTs.ResizeSensor` and passes plain props (D10). Dart reads
the flag once per page, from `ResizeSensorImplementation.useTypeScript`, which
the app sets at startup (D4, D11). Sizes are whole pixels in both versions. A
failure fallback to Dart is `none`.

**Accepted differences:** none.

## Lifecycle ownership

| Resource creation | Owner and lifetime | Disposer | Ordering / late completion | Idempotency proof |
|---|---|---|---|---|
| Animation frame requested at mount | the component instance, until the frame runs or unmount | `cancelAnimationFrame` in unmount | a frame that fires after unmount does nothing (`RS-06`) | unmount twice in the parity file |
| Scroll listeners on the sensor nodes | the component instance, mount to unmount | `removeEventListener` in unmount | removed before the nodes leave the DOM | unmount twice in the parity file |

## Shared-infrastructure exceptions

None.

## Ordered slices

| ID | Depends on | Outcome | Focus | Done when |
|---|---|---|---|---|
| `source-contract` | — | Source behavior and plan are approved | source and judge | `REVIEW.md` passes for this plan, and a named human approves it |
| `judge` | `source-contract` | The parity file passes on untouched Dart, flag off | `test/component/resize_sensor_parity_test.dart` | `RS-01` to `RS-07` pass at the slice SHA |
| `browser-test` | `judge` | `BT-01` passes on Dart in a demo page | demo page and browser test | `BT-01` passes, flag off |
| `ts-package` | `browser-test` | The TypeScript component passes its own tests | `packages/ui_ts` | `pnpm -F @example/ui-ts run check` passes |
| `flag-routing` | `ts-package` | The flag selects the full TypeScript implementation | `ResizeSensorComponent` render | every case passes with the flag off and on |

Each slice is one cohesive observable seam, not a file list or unrelated batch.

## Exact acceptance

| Check | Command / procedure | Expected evidence |
|---|---|---|
| Source | `dart run build_runner test -- -p chrome test/component_test.dart --plain-name ResizeSensor` | 79 passed, flag off |
| TypeScript package | `pnpm -F @example/ui-ts run check` | typecheck, lint, and tests pass |
| Interop / consumers | `dart run build_runner test -- -p chrome test/util_test.dart --plain-name rem_util`, flag off and on | 39 passed in each state |
| Application | `pnpm -F @example/ui-ts run test:browser`, flag off and on | `BT-01` passes in each state |
| Flag selection | parity file group "flag missing" and "flag false" render Dart, "flag true" renders TypeScript; the Dart code and the flag checks remain | each group passes |
| Generated output | `dart run build_runner build --delete-conflicting-outputs`, then `git status --porcelain` | clean diff |
| Changed-path scope | `git diff --name-only master...<last_verified_sha>` | every path classified: modernization, campaign tooling, shared infrastructure, candidate implementation, test harness, or unrelated |
| Current-semantic-SHA review | `dart-to-ts-migration-reviewer` reads the diff at `last_verified_sha` | review and acceptance evidence name `last_verified_sha` |

Diff changed paths against `branches.prBase` from the campaign contract, which
is the branch this campaign's pull request targets (default `master`). Diffing
against anything else classifies changes relative to a branch the pull request
does not target.

`last_verified_sha` is the current semantic SHA: the exact commit whose code,
configuration, WORK, and MIGRATION bytes were reviewed and accepted. Later
commits may touch only this campaign's `RUN.md`; a semantic path touched and
then reverted still invalidates the evidence. Any other dirty path also
invalidates it. Unrelated repairs stay outside campaign slices.

## Risks

- An app that turns the flag on without loading `lib/js/ui_ts.js` gets no sensor. Detection: the wrapper throws a named error in development. Owner: `pat-example`. A silent return to Dart when TypeScript fails is a risk, not a mitigation, unless the plan records that exception.
- The built file drifts from its source. Detection: CI rebuilds it and fails on a diff (D9). Owner: `pat-example`.

## Approval

A named human approves this plan by running
`scripts/approve_dart_to_ts_plan.py` with their identity. That command writes
`plan_status`, `plan_revision`, and the approval identity and date, so the
approval commit belongs to the person who made the decision. Never edit those
fields by hand, and never treat a comment as approval.

The command refuses a plan that is not ready. The working tree must be clean,
`REVIEW.md` must describe this plan with no open findings, the modernization
baseline must be recorded and be an ancestor, and no unresolved slot may
remain. Each later approved amendment establishes the next revision. No
TypeScript target implementation starts before approval.

## Amendments

- None.
