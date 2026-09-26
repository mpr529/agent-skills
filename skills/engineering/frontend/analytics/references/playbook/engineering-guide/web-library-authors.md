# For Web Library Authors

[← Engineering Guide](README.md) · [← Playbook](../README.md)

For libraries, packages, Microfrontends or any other code that is not itself an 'application'. Libraries should be analytics-aware without being analytics-opinionated.

## Project Setup

Import the api from the Analytics package. This will provide your code with a default no-op implementation. It is the application's responsibility to switch the implementation to a properly configured concrete instance at runtime.

### TypeScript

```typescript
pnpm install @workiva/analytics
// ...
import api as analytics from '@workiva/analytics';
```

### Dart

```yaml
dependencies:
  analytics:
    hosted:
      name: analytics
      url: https://pub.workiva.org
    version: ^1.0.0
```

```dart
import 'package:analytics/api.dart' as analytics;
```

> **Note:** Do not import the sdk into your library code.

## Track Events

There are two ways to track events:

1. **Autocaptured Events:** UI components are flagged to emit an event when the user clicks on them
2. **Precision Events:** explicitly instrumented in code

### 1. Autocaptured Events

Autocaptured Events are those that are automatically emitted when a user clicks on a UI element.

An analytics agent runs in the background and emits an event whenever a user clicks on an element that has a `data-automation-id`. The `data-automation-id` should follow the same naming convention established in [Event Naming](../governance-and-taxonomy.md#event-naming).

Use autocaptured events when you have high confidence that the event data will be useful, but have not yet received an explicit request to track the interactions.

### 2. Precision Events

Precision events are those that are explicitly instrumented in code.

- Use the event naming pattern established in [Event Naming](../governance-and-taxonomy.md#event-naming).
- Use the property naming pattern established in [Property Naming](../governance-and-taxonomy.md#property-naming).

**TypeScript:**

```typescript
analytics.track('Add Process to Risk');

const event = {
  event_type: "Button Clicked",
  event_properties
};
analytics.track(event);
```

**Dart:**

```dart
analytics.track('Add Process to Risk');

final event = {
  event_type: "Button Clicked",
  event_properties
};
analytics.track(event);
```

## Support & Debugging

Use this section when things don't look quite right or you're validating your implementation.

### Common Issues to Watch For

- **Duplicate Events:** Avoid placing tracking in components that rerender without lifecycle protection.
- **PII Violation:** Do not send emails, names, or other personally identifiable information.

### Debugging Tips

- Use browser devtools to inspect network requests to:
  - `https://app.wdesk.com/s/amplitude-proxy/api/2/httpapi` (production environments)
  - `https://app.wdesk.org/s/amplitude-proxy/api/2/httpapi` (development environments)
- Leverage the Amplitude Chrome Extension, which has been approved for use by Infosec.

## Maintenance Best Practices

Analytics isn't fire-and-forget—these practices will help you keep your data useful and trustworthy over time.

### Version Control Your Tracking Plan

Use comments in code to document event purpose and expected parameters.

### Schema Hygiene

- Prefer consistent naming across teams
- Avoid dynamically generated property names
- Review your event schema in Amplitude regularly for unused or erroneous events

### SDK Upgrades

- Monitor release notes for Amplitude SDK updates
- Plan to upgrade SDKs quarterly (or alongside dependency upgrades)

### Code Reviews

Incorporate analytics into PR checklists:

- Events follow naming conventions
- No PII is exposed
- Tracking is placed appropriately in lifecycle

### Deprecating Events

- Mark events as deprecated in your tracking plan and inform data consumers
- Do not simply stop emitting events—coordinate with analysts to sunset safely
