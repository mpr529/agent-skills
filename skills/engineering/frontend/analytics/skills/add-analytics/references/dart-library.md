# Dart Library

A library or shared package emits through the analytics API only. It receives a no-op provider by default; the host application swaps in the real one at runtime. Never initialize the SDK, register a provider, or import `package:analytics/amplitude_sdk.dart` in library code.

## Install

```yaml
dependencies:
  analytics:
    hosted:
      name: analytics
      url: https://pub.workiva.org
    version: ^1.0.0
```

## Emit events

```dart
import 'package:analytics/analytics.dart';

track('Create Document');

trackEvent(AnalyticEvent(
  'Add Sub Process',
  properties: {
    'object_id': '123',
    'object_type': 'control',
  },
));
```

`AnalyticEvent` also accepts `groups` and `groupProperties` maps; use them only for group types the playbook has approved.

## Notes

- For unit tests, `TestProvider` (test code only) is in [testing.md](testing.md).
- If the library needs UI context (which surface triggered the action), take it as a parameter and send it as `initiated_from` rather than emitting a different event per surface.
