# TypeScript Micro-frontend

An MFE runs inside a host shell that owns the Amplitude SDK. The MFE registers a bridge provider and emits through the shared API; it never initializes Amplitude or holds an API key.

## Install

```bash
pnpm install @workiva/analytics
```

## Register the bridge provider early in the MFE entrypoint

```ts
import { AmplitudeMFEProvider } from '@workiva/analytics/browser-sdk';

new AmplitudeMFEProvider().register();
```

## Emit events

```ts
import { analytics } from '@workiva/analytics';

analytics.track('Add Process to Risk');

analytics.track({
  event_type: 'Create Spreadsheet',
  event_properties: { initiated_from: 'toolbar' },
});
```

The object form uses Amplitude's `event_type` / `event_properties` keys.

## Notes

- `register()` is a no-op on `localhost` by design, so a dev server emits nothing; keep this provider in the entrypoint. For unit tests, `TestProvider` is in [testing.md](testing.md).
- Do not set global properties from an MFE; the host owns `organization_id` and `workspace_id`.
- In React, emit lifecycle events from `useEffect` with an empty dependency array, not from the render body.
