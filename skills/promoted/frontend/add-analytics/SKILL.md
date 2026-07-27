---
name: add-analytics
description: >
  Add analytics to a TypeScript app, micro-frontend, or shared library, including SDK setup, provider registration, required feature flags, global properties, and event instrumentation.
metadata:
  owner: FEDX
  version: "1.0.0"
---

# Enabling Analytics in a TypeScript Project

Use this skill when the user wants add analytics to a TypeScript codebase that uses `@workiva/analytics`, especially for one of these integration patterns:

- micro-frontend authors
- application authors
- library authors
- Node CLI authors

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

## Common pitfalls

- Initializing the SDK inside a shared library
- Forgetting to register the provider early in app startup
- Omitting `organization_id` and `workspace_id` from global properties in app integrations
- Expecting `AmplitudeMFEProvider` to register on localhost

## Decision guide

- If the user says **micro-frontend**, use the micro-frontend pattern.
- If the user says **app**, **application**, or asks about feature flags or global properties, use the application pattern.
- If the user says **library**, **SDK wrapper**, or **shared package**, use the library pattern.
- If the project type is not explicit:
  - Ask the user which pattern should be used if the runtime supports clarification.
  - Otherwise infer it from whether the codebase owns bootstrapping or is embedded in another host.

## References

- [Testing notes](references/testing-notes.md)
