---
name: add-analytics
description: >
  Add analytics to a TypeScript app, micro-frontend, or shared library, including SDK setup, provider registration, required feature flags, global properties, event instrumentation, and the Data Collection Guidelines that govern which event properties may be collected.
metadata:
  owner: FEDX
  version: "1.1.0"
---

# Enabling Analytics in a TypeScript Project

Use this skill when the user wants add analytics to a TypeScript codebase that uses `@workiva/analytics`, especially for one of these integration patterns:

- micro-frontend authors
- application authors
- library authors
- Node CLI authors

## Data collection guidelines

Every event and property added through this skill must follow the **Data Collection Guidelines**, which are linked from the [Amplitude Playbook](https://github.com/Workiva/analytics/tree/master/docs/playbook) and the "Enabling Analytics" tutorial. Read [references/data-collection-guidelines.md](references/data-collection-guidelines.md) before writing instrumentation.

Customers place contractual restrictions on identifiable usage data, and some contracts allow Workiva to use only de-identified or anonymized usage data outside of providing customer services and support. That makes the following non-negotiable:

- **Do not** add identifiable, sensitive, contractually restricted, or otherwise unauthorized data to an event. This includes names, emails, user-typed text, document or file titles, cell values, search queries, credentials, and financial or other regulated data.
- **Do** use de-identified or anonymized values instead: approved opaque identifiers such as `organization_id` and `workspace_id`, hashed or surrogate ids, counts, durations, booleans, enums, and bucketed ranges.
- **Do** follow the [Amplitude Playbook](https://github.com/Workiva/analytics/tree/master/docs/playbook) taxonomy and the event and property patterns already used in the codebase rather than inventing new ones.
- **Ask for human review** when a proposed event or property may be sensitive, identifiable, contractually restricted, or outside approved patterns. Flag the uncertainty, leave the questionable property out, and say what you omitted and why. Never invent a property to make an event look more complete.

New events and properties are expected to be reviewed against customer data-use restrictions and approved data collection patterns before they ship. When in doubt, stop and ask.

## What to do

1. Identify the project type.
   - **Micro-frontend**: owns UI inside a host shell and should register `AmplitudeMFEProvider`.
   - **Application**: owns SDK initialization and configuration and should create and register `AmplitudeESMProvider`.
   - **Library**: should not initialize the SDK; it should only emit events through the analytics API.
   - **Node CLI**: owns SDK initialization and configuration and should create and register `AmplitudeCLIProvider`.

2. Add the dependency.

```bash
pnpm install @workiva/analytics
```

3. Apply the correct implementation pattern.

## Micro-frontend pattern

Use this when the codebase is a micro-frontend.

### Steps

1. Import analytics early in the app entrypoint.
2. Register the browser provider with `AmplitudeMFEProvider`.
3. Add event instrumentation.

### Example

```ts
import { analytics } from '@workiva/analytics';
import { AmplitudeMFEProvider } from '@workiva/analytics/browser-sdk';

new AmplitudeMFEProvider().register();
```

### Tracking events

Explicit precision events can be sent with either a string or an object:

```ts
analytics.track('Add Process to Risk');

analytics.track({
  event_type: 'Create Spreadsheet',
  event_properties: {
    initialized_from: 'toolbar',
  },
});
```

Event properties must satisfy the [data collection guidelines](references/data-collection-guidelines.md).

### Important note

`AmplitudeMFEProvider` does not register on localhost deployments. For local testing, use the `TestProvider`. See `references/testing-notes.md`.

## Application pattern

Use this when the codebase owns analytics initialization and configuration.

### Steps

1. Import `AmplitudeESMProvider`.
2. Evaluate the required feature flags as early as possible.
3. Create and register the provider only when analytics is enabled.
4. Set global event properties for all events.

### Required feature flags

- `enable-amplitude`
- `analytics-opt-out`

Analytics defaults ON. `enable-amplitude` defaults to `true`; it exists only to optionally turn Amplitude off for a specific customer, so evaluate it with a default of `true`. Autocapture is always enabled and is no longer gated behind a feature flag.

### Example

```ts
import { AmplitudeESMProvider } from '@workiva/analytics/browser-sdk';

const enableAmplitude = useVariation<boolean>('enable-amplitude', true);
const optOut = useVariation<boolean>('analytics-opt-out', false);

if (enableAmplitude) {
  const provider = AmplitudeESMProvider.create({
    userId: 'user123',
    optOut,
  });

  provider.register();

  provider.setGlobalProperties({
    organization_id: 'org_123',
    workspace_id: 'workspace_456',
  });
}
```

### Required global properties

All events must include:

- `organization_id`
- `workspace_id`

## Library pattern

Use this when the codebase is a shared library or package that runs inside a host application.

### Rules

- Do **not** initialize the SDK.
- Import the analytics API only.
- Emit events and rely on the host app to provide the concrete provider at runtime.

### Example

```ts
import { track, trackEvent } from '@workiva/analytics';

track('Create Document');

trackEvent(AnalyticEvent(
  'Add Sub Process',
  event_properties: {
    object_id: '123',
    object_type: 'control',
  }
));
```

Event properties must satisfy the [data collection guidelines](references/data-collection-guidelines.md).



## Node CLI pattern

Use this when the codebase is a Node CLI.

### Steps

1. Import analytics early in the CLI entrypoint.
2. Register the provider with `AmplitudeCLIProvider`.
3. Add event instrumentation.
4. Await the `flush` method.

### Example

```ts
import { analytics } from '@workiva/analytics';
import { AmplitudeCLIProvider } from '@workiva/analytics/cli-sdk'

const apiKey = process.env.AMPLITUDE_API_KEY
if (apiKey) {
  // logLevel 1 = Error (numeric LogLevel enum from @amplitude/analytics-core)
  new AmplitudeCLIProvider({ apiKey, appName: 'JiraAgentGHA', logLevel: 1 as never }).register()
}
```

### Tracking events

Explicit precision events can be sent with either a string or an object:

```ts
analytics.track('Add Process to Risk');

analytics.track({
  event_type: 'Create Spreadsheet',
  event_properties: {
    initialized_from: 'toolbar',
  },
});
```

Event properties must satisfy the [data collection guidelines](references/data-collection-guidelines.md).

### Flushing events

Flush events before the Node CLI process terminates:

```ts
await analytics.flush();
```

## Output guidelines

When helping a user, produce:

- the correct integration pattern for their project type
- a minimal code snippet they can paste into their codebase
- any required feature flags or global properties
- a note about localhost testing behavior when relevant
- event instrumentation examples when they ask how to track usage
- an explicit callout of any property you left out, or any question that needs human review, because the data may be identifiable, sensitive, contractually restricted, or outside approved patterns

## Common pitfalls

- Initializing the SDK inside a shared library
- Forgetting to register the provider early in app startup
- Omitting `organization_id` and `workspace_id` from global properties in app integrations
- Expecting `AmplitudeMFEProvider` to register on localhost
- Putting identifiable, sensitive, or customer-content-derived values in `event_properties`
- Inventing event or property names instead of reusing the Amplitude Playbook taxonomy
- Guessing at a questionable property instead of omitting it and asking for review

## Decision guide

- If the user says **micro-frontend**, use the micro-frontend pattern.
- If the user says **app**, **application**, or asks about feature flags or global properties, use the application pattern.
- If the user says **library**, **SDK wrapper**, or **shared package**, use the library pattern.
- If the project type is not explicit:
  - Ask the user which pattern should be used if the runtime supports clarification.
  - Otherwise infer it from whether the codebase owns bootstrapping or is embedded in another host.

## References

- [Data collection guidelines](references/data-collection-guidelines.md)
- [Amplitude Playbook](https://github.com/Workiva/analytics/tree/master/docs/playbook)
- [Testing notes](references/testing-notes.md)
