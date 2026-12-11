# Dart Micro-frontend

An MFE runs inside a host shell that owns the Amplitude SDK. The MFE registers a bridge provider and emits through the shared API; it never initializes Amplitude or holds an API key.

## Install

```yaml
dependencies:
  analytics:
    hosted:
      name: analytics
      url: https://pub.workiva.org
    version: ^1.0.0
```

## Register the bridge provider early in the MFE entrypoint

```dart
import 'package:analytics/amplitude_sdk.dart';

AmplitudeMFEProvider().register();
```

## Emit events

```dart
import 'package:analytics/analytics.dart';

track('Add Process to Risk');

trackEvent(AnalyticEvent(
  'Create Spreadsheet',
  properties: {'initiated_from': 'toolbar'},
));
```

## Notes

- `register()` skips on `localhost` by design, so a dev server emits nothing; keep this provider in the entrypoint. For unit tests, `TestProvider` is in [testing.md](testing.md).
- Do not set global properties from an MFE; the host owns `organization_id` and `workspace_id`.
- Autocapture: elements with a `data-automation-id` are captured by the host's agent. Name the id with the same Title Case convention as events.
