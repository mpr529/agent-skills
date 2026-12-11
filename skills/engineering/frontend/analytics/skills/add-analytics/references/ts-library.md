# TypeScript Library

A library or shared package emits through the `analytics` API only. It receives a no-op provider by default; the host application swaps in the real one at runtime. Never initialize the SDK, register a provider, or import from `@workiva/analytics/browser-sdk` in a library.

## Install

```bash
pnpm install @workiva/analytics
```

## Emit events

```ts
import { analytics } from '@workiva/analytics';

analytics.track('Create Document');

analytics.track({
  event_type: 'Add Sub Process',
  event_properties: {
    object_id: '123',
    object_type: 'control',
  },
});
```

The object form uses Amplitude's `event_type` / `event_properties` keys. This is the entire public API a library needs: `analytics.track` and, for non-browser callers, `analytics.flush()`.

## Notes

- For unit tests, `TestProvider` (test code only) is in [testing.md](testing.md).
- If the library needs UI context (which surface triggered the action), take it as a parameter and send it as `initiated_from` rather than emitting a different event per surface.
