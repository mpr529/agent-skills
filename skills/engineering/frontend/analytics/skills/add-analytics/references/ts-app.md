# TypeScript Application

The application owns SDK initialization. Everything downstream (MFEs, libraries) emits through the shared `analytics` API and relies on the provider you register here.

## Install

```bash
pnpm install @workiva/analytics
```

## Initialize once, as early as possible

Two feature flags gate analytics. Evaluate both with your app's feature-flag client before creating the provider:

- `enable-amplitude` - defaults to `true`; exists only to turn Amplitude off for a specific customer.
- `analytics-opt-out` - defaults to `false`; passed through as `optOut`.

```ts
import { AmplitudeESMProvider } from '@workiva/analytics/browser-sdk';

// Replace `flags.boolean(...)` with the app's feature-flag client. The defaults matter.
const enableAmplitude = flags.boolean('enable-amplitude', true);
const optOut = flags.boolean('analytics-opt-out', false);

if (enableAmplitude) {
  const provider = AmplitudeESMProvider.create({
    userId: session.userResourceId, // pseudonymized id, never an email or name
    optOut,
    enableAutocapture: true, // required field; autocapture is on by default at Workiva
  });
  provider.register();

  // Required on every event. Keep global properties to these two unless the
  // playbook documents another approved global property.
  provider.setGlobalProperties({
    organization_id: session.organizationId,
    workspace_id: session.workspaceId,
  });
}
```

`AmplitudeESMProvider.create` selects the API key and proxy `serverUrl` for the current Workiva environment and applies the required security plugins; do not pass an API key or configure Amplitude directly.

If the app has no feature-flag client or no session object yet, still register `AmplitudeESMProvider` in the bootstrap path: use the flag defaults (`true`, `false`) with a `TODO` naming the two flags, pass the best available pseudonymized id, and call out the gap in your response. Do not substitute `TestProvider` in application code and do not stop to ask; the production wiring is the deliverable, the missing inputs are a follow-up.

## Emit events

```ts
import { analytics } from '@workiva/analytics';

analytics.track('Create Spreadsheet');

analytics.track({
  event_type: 'Create Spreadsheet',
  event_properties: { initiated_from: 'toolbar' },
});
```

The object form uses Amplitude's `event_type` / `event_properties` keys.

## Notes

- `register()` is a no-op on `localhost` by design; keep this provider in the bootstrap path. For unit tests, `TestProvider` is in [testing.md](testing.md).
- `provider.setUserId`, `provider.setOptOut`, and `provider.reset()` (on logout) are available for session changes.
