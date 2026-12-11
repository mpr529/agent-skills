# Dart Application

The application owns SDK initialization. Everything downstream emits through the shared API and relies on the provider you register here.

## Install

```yaml
dependencies:
  analytics:
    hosted:
      name: analytics
      url: https://pub.workiva.org
    version: ^1.0.0
```

## Initialize once, as early as possible

Gate initialization behind the `enable-amplitude` feature flag (default `true`) and pass `analytics-opt-out` (default `false`) as `optOut`. `AmplitudeHostProvider.create` loads the Amplitude bundle, selects the API key and proxy for the current environment, and applies the required security controls; do not configure Amplitude directly.

```dart
import 'package:analytics/amplitude_sdk.dart';

Future<void> initAnalytics(StaticAssetLoader assetLoader) async {
  // Replace `flags.boolean(...)` with the app's feature-flag client. The defaults matter.
  final enableAmplitude = flags.boolean('enable-amplitude', defaultValue: true);
  final optOut = flags.boolean('analytics-opt-out', defaultValue: false);
  if (!enableAmplitude) return;

  final provider = await AmplitudeHostProvider.create(
    AmplitudeProviderConfig(
      userId: session.userResourceId, // pseudonymized id, never an email or name
      optOut: optOut,
      enableAutocapture: true,
    ),
    assetLoader,
  );
  provider.register();

  // Required on every event. Keep global properties to these two unless the
  // playbook documents another approved global property.
  provider.setGlobalProperties({
    'organization_id': session.organizationId,
    'workspace_id': session.workspaceId,
  });
}
```

If the app has no feature-flag client or no session object yet, still register `AmplitudeHostProvider` in the bootstrap path: use the flag defaults with a `TODO` naming the two flags, pass the best available pseudonymized id, and call out the gap in your response. Do not substitute `TestProvider` in application code and do not stop to ask.

## Emit events

```dart
import 'package:analytics/analytics.dart';

track('Create Document');

trackEvent(AnalyticEvent(
  'Create Document',
  properties: {
    'document_type': 'spreadsheet',
    'initiated_from': 'toolbar',
  },
));
```

## Notes

- `register()` is a no-op on `localhost` by design; keep this provider in the bootstrap path. For unit tests, `TestProvider` is in [testing.md](testing.md).
- `provider.flush()` sends buffered events immediately; `provider.setGlobalProperties` may be called again when the workspace changes.
