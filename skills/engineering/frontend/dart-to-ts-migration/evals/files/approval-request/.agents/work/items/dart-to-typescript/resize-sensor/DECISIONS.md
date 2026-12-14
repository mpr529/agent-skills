---
schema_version: 2
planning_mode: together
---

# Decisions: `ResizeSensor`

Every decision that shapes this plan: each question you asked, with the answer
and the person who gave it, and each decision you made without asking, with
your reasons. Write an entry before you ask the question, and complete it when
the answer arrives.

## Decisions

### D1 — answered — Which commit marks the Dart cleanup as finished

- **Question:** Which commit proves that the Dart cleanup for `ResizeSensor` is finished?
- **Stop the line:** modernization
- **Why it matters:** TypeScript work starts from that commit, and the parity tests freeze its behavior.
- **Options:** (a) today's `master`, `3f1c2a9e8`: the class component and the old test style stay, and neither changes behavior. (b) Convert the component and its tests first, in a separate change, and start from that commit.
- **Recommendation:** (a). The remaining cleanup does not change behavior, and (b) breaks callers.
- **Answer:** Use your recommendation.
- **Answered by:** pat-example, 2026-11-17

### D2 — answered — Does the flag also switch the deprecated copy

- **Question:** Should the flag also switch the deprecated `ResizeSensor` in `lib/src/component/_deprecated/`?
- **Why it matters:** Including it doubles the parity cases and adds a second consumer API.
- **Options:** (a) No. It stays Dart in both flag states. (b) Yes. Both copies switch together.
- **Recommendation:** (a). It keeps the campaign to one component. Removing the deprecated copy is separate work.
- **Answer:** Use your recommendation.
- **Answered by:** pat-example, 2026-11-17

### D3 — answered — How we prove the TypeScript version works in a browser

- **Question:** No browser test covers `ResizeSensor`. Should the campaign add one, or waive the requirement?
- **Stop the line:** browser test
- **Why it matters:** Unit tests cannot see real layout, so without a browser test nothing proves that resizes are detected in a page.
- **Options:** (a) Add a slice that writes one browser test of a demo page, run with the flag off and on. (b) Waive the requirement, and accept unit tests as the only proof.
- **Recommendation:** (a). It covers the two parts that a component test cannot see.
- **Answer:** Use your recommendation.
- **Answered by:** pat-example, 2026-11-17

### D4 — answered — How `example_ui` learns the flag value

- **Question:** How does the package learn whether the flag is on?
- **Why it matters:** The package has no LaunchDarkly client, and every consuming app must be able to set the value.
- **Options:** (a) The app sets `ResizeSensorImplementation.useTypeScript` at startup from its own LaunchDarkly client. (b) The package reads LaunchDarkly itself.
- **Recommendation:** (a). It is typed, and it affects only this component. An app that does nothing stays on Dart.
- **Answer:** Use your recommendation.
- **Answered by:** pat-example, 2026-11-17

### D5 — answered — How the TypeScript code reaches the page

- **Question:** How does an app load the TypeScript component?
- **Why it matters:** The wrapper can render it only if the script is on the page.
- **Options:** (a) The app loads `lib/js/ui_ts.js` with a script tag, as `doc/wrapping_js_components.md` says. (b) The package injects the script itself.
- **Recommendation:** (a). The architecture document already tells apps to load a script for a wrapped component.
- **Answer:** Use your recommendation.
- **Answered by:** pat-example, 2026-11-17

### D6 — assumed — Keep the Dart API when the flag is on

- **Question:** Does `ResizeSensorComponent` stay the public wrapper when the flag is on?
- **Why it matters:** Callers hold refs to it and call `forceResetDetachedSensor()`.
- **Options:** (a) Keep it, and forward to the TypeScript component. (b) Return the TypeScript component directly, which changes the ref type.
- **Recommendation:** (a). `RS-04` and every caller's ref keep working. If this is wrong, the seam moves to the factory, and slices `ts-package` and `flag-routing` are rewritten.
- **Answer:** Keep `ResizeSensorComponent` as the wrapper in both flag states.
- **Answered by:** pending

### D7 — assumed — One new test file judges both versions

- **Question:** Do the parity cases live in one new file, or in the existing tests?
- **Why it matters:** The judge must not change while the implementation changes.
- **Options:** (a) One new file that runs each case with the flag off and on. (b) Edit the existing tests to run twice.
- **Recommendation:** (a). The existing tests stay a clean record of today's behavior. If this is wrong, only slice `judge` changes.
- **Answer:** One new parity file. The existing tests stay unchanged.
- **Answered by:** pending

### D8 — assumed — Where the TypeScript code lives

- **Question:** Where does the TypeScript package live?
- **Why it matters:** CI, the build, and the app's script path depend on it.
- **Options:** (a) `packages/ui_ts`, a new pnpm workspace package. (b) A separate repository.
- **Recommendation:** (a). The repo already has a pnpm workspace. Moving it later changes one path in CI and the build.
- **Answer:** `packages/ui_ts`, built with `tsc` and Vite, linted with ESLint.
- **Answered by:** pending

### D9 — assumed — The built file is committed and checked in CI

- **Question:** Is `lib/js/ui_ts.js` committed, or built by each consumer?
- **Why it matters:** Dart consumers cannot run pnpm.
- **Options:** (a) Commit it, and fail CI when a rebuild changes it. (b) Build it in each consumer.
- **Recommendation:** (a). Dart consumers get it with the package. If this is wrong, one CI job is removed.
- **Answer:** Commit the built file, and check it in CI.
- **Answered by:** pending

### D10 — assumed — Dart decides which props reach the DOM

- **Question:** Which side filters the props that reach the outer element?
- **Why it matters:** `RS-05` requires the same DOM in both flag states.
- **Options:** (a) The Dart wrapper filters them, and passes plain props to TypeScript. (b) TypeScript filters them.
- **Recommendation:** (a). Dart already knows which props it consumes. If this is wrong, TypeScript must reproduce Dart's prop rules, and `RS-05` and slice `flag-routing` change.
- **Answer:** The Dart wrapper filters props in both flag states.
- **Answered by:** pending

### D11 — assumed — Read the flag once per page

- **Question:** Is the flag read once per page, or on every render?
- **Why it matters:** A flag that changes mid-page would remount every sensor.
- **Options:** (a) Read once at startup. (b) Read on every render.
- **Recommendation:** (a). LaunchDarkly changes take effect on the next page load. If this is wrong, the wrapper reads the value in render, and one parity group is added.
- **Answer:** Read once per page.
- **Answered by:** pending

### D12 — assumed — Order of the work

- **Question:** In what order do the slices run?
- **Why it matters:** The judge must pass on Dart before any TypeScript exists.
- **Options:** (a) `judge`, `browser-test`, `ts-package`, `flag-routing`. (b) Start with `ts-package`.
- **Recommendation:** (a). Each slice is proven before the next starts. If this is wrong, only the order of the table changes.
- **Answer:** `judge`, then `browser-test`, `ts-package`, and `flag-routing`.
- **Answered by:** pending

### D13 — answered — Must the cleanup also move off `dart:html`

- **Question:** The Dart analyzer reports that `resize_sensor.dart` and `rem_util.dart` use `dart:html`, which Dart has deprecated. Must the cleanup move them off it before TypeScript work starts?
- **Stop the line:** review blocked
- **Why it matters:** The answer can move the cleanup commit, which every slice starts from.
- **Options:** (a) No. Keep `3f1c2a9e8` as the cleanup commit. Moving off `dart:html` is work for the whole package. (b) Yes. Move these two files to `package:web` first, in a separate change.
- **Recommendation:** (a). The deprecation affects the whole package, and this campaign leaves the Dart code unchanged.
- **Answer:** Use your recommendation.
- **Answered by:** pat-example, 2026-11-17

## Still to ask

- None.
