---
name: add-analytics
description: >
  Use when writing code that adds or changes Amplitude analytics in a TypeScript or Dart
  project on the Workiva analytics package - installing it, registering a provider,
  setting feature flags or global properties, or emitting specific events and properties.
metadata:
  owner: FEDX
  version: "2.0.0"
---

# Add Analytics

Instrument a codebase with the Workiva analytics package. This skill owns SDK setup and call patterns; it does not decide what to track. If an `ANALYTICS-PLAN.md` governs the work, `analytics-implementation` owns the workflow and uses this skill for the code.

## Steps

1. **Read the [Data Collection Guidelines](../../references/playbook/data-collection-guidelines.md)** before choosing any property. It is the only list of what may not be sent, and it says what to do when a property is questionable. Do not restate it; apply it.

2. **Identify the language and project type**, then read exactly one reference file:

   | Language | Project type | Read |
   | --- | --- | --- |
   | TypeScript (`package.json`) | Application - owns bootstrapping, initializes the SDK | [references/ts-app.md](references/ts-app.md) |
   | TypeScript | Micro-frontend - UI hosted inside a shell | [references/ts-mfe.md](references/ts-mfe.md) |
   | TypeScript | Library or shared package - runs inside a host | [references/ts-library.md](references/ts-library.md) |
   | TypeScript | Node CLI, script, or GitHub Action - no browser | [references/ts-cli.md](references/ts-cli.md) |
   | Dart (`pubspec.yaml`) | Application | [references/dart-app.md](references/dart-app.md) |
   | Dart | Micro-frontend | [references/dart-mfe.md](references/dart-mfe.md) |
   | Dart | Library or shared package | [references/dart-library.md](references/dart-library.md) |

   If the type is not stated, infer it: code that owns the entrypoint and bootstraps the app is an application; code embedded in a host shell is an MFE; code published for other packages to import is a library. Ask only if the codebase is genuinely ambiguous and the runtime lets you.

3. **Match the codebase before adding new patterns.** Search for an existing analytics helper, wrapper, or event-name constants module and extend it rather than calling the SDK directly from UI code. Search for the literal event name before creating a new one; reuse an existing event plus a distinguishing property (`initiated_from`) over a near-duplicate event.

4. **Instrument.** Event names are Title Case `Verb Object [Context]` (`Create Document From Template`); property keys are `snake_case`. Emit once, at the committed action (save, submit, blur), never on render, keystroke, scroll, or drag. Keep event names and property keys in constants.

5. **Deliver the production wiring.** Both browser Amplitude providers skip registration on `localhost` by design, so a dev server emits nothing. That is not a reason to swap providers: register the real provider in application code. If you are writing tests for the instrumentation, or the user asks how to see events locally, read [references/testing.md](references/testing.md) for `TestProvider`.

## What to deliver

- The dependency added and the provider registered per the reference file, with any required feature flags and global properties.
- The instrumentation, following the repo's existing analytics helper if one exists.
- A callout of every property you left out because it is identifiable, sensitive, customer content, or unverified, with who should confirm it. Omitting a property and saying so is the correct outcome; guessing is not.

## Pitfalls not implied by the reference files

- Initializing the SDK inside a library or MFE. Only applications create an Amplitude provider with an API key.
- Expecting events from `localhost`. Use `TestProvider`.
- Reading the wrong reference: `AmplitudeESMProvider` is TypeScript only; the Dart application provider is `AmplitudeHostProvider`.
