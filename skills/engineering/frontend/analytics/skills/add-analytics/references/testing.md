# Testing Analytics Locally

Both browser Amplitude providers (`AmplitudeESMProvider`, `AmplitudeMFEProvider`, and their Dart equivalents) skip registration when the hostname is `localhost`, so a dev server sends nothing to Amplitude and `analytics.track` hits the default no-op provider. That is intended: it keeps development events out of production data.

`TestProvider` records events in memory and can echo them to the console. Use it in unit tests and, if the developer wants to see events locally, behind an explicit dev-only branch. It never replaces the Amplitude provider in the production bootstrap path; the code you deliver registers the real provider, and `TestProvider` is an addition for tests.

## TypeScript

```ts
import { TestProvider } from '@workiva/analytics/browser-sdk';
import { analytics } from '@workiva/analytics';

const testProvider = new TestProvider(true); // true = also log to console
testProvider.register();

analytics.track('Create Document');

expect(testProvider.getEvents()).toContain('Create Document');
testProvider.clearEvents();
```

## Dart

```dart
import 'package:analytics/analytics.dart';
import 'package:analytics/test.dart';

final testProvider = TestProvider(logToConsole: true);
testProvider.register();

track('Create Document');

expect(testProvider.getStringEvents(), contains('Create Document'));
testProvider.clearEvents();
```

## Verifying in a deployed environment

Runtime verification against the Amplitude development project is the only proof an event fires with the right properties. Use Amplitude's Ingestion Debugger or User Lookup, or append `?logger=analytics` to the page URL to have the browser providers log each event to the console.
