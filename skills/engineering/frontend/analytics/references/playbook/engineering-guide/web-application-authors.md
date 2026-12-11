# For Web Application Authors

[← Engineering Guide](README.md) · [← Playbook](../README.md)

For web applications, like Wdesk or Carbon.

## Project Setup

### TypeScript

```typescript
pnpm install @workiva/analytics
// ...
import sdk as analytics from '@workiva/analytics';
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
import 'package:analytics/sdk.dart' as analytics;
```

## Initialize The SDK

As an application author, you're responsible for securely initializing the Amplitude SDK and configuring it according to our standards. This setup ensures that all analytics events—whether from your code or a downstream library—are correctly routed, sanitized, and governed.

### Your Responsibilities

As the application owner, you must:

- Initialize the SDK once, as early as possible in the app lifecycle
- Use the correct API key for the current environment (dev/staging/prod)
  - **Production Environments:** `3f4448610ba2d98b3e21bc776a8bc079`
  - **Development Environments:** `2c56bf90a734a98209c85b761c1e770`
- Use the correct `serverUrl` for the current environment
  - wk-dev
  - staging — `https://staging.wdesk.org/s/amplitude-proxy/api/2/httpapi`
  - demo
  - pentest
  - sandbox
  - prod-us — `https://app.wdesk.com/s/amplitude-proxy/api/2/httpapi`
  - prod-eu — `https://app.wdesk.com/s/amplitude-proxy/api/2/httpapi`
  - prod-apac
- Apply required security settings, including disabling default behaviors we don't permit
- Ensure that global event properties are correctly populated as early as possible

### Required Configuration

Here's a base configuration that meets our security and quality standards:

**TypeScript:**

```typescript
import sdk as analytics, SafeEventPlugin from '@workiva/analytics';

analytics.add(new SafeEventPlugin());

analytics.init(apiKey, {
  autocapture: {
    attribution: false,
    fileDownloads: false,
    formInteractions: false,
    pageViews: {
      trackHistoryChanges: 'pathOnly',
    },
  },
  serverUrl: serverUrl,
  userId, // This should be the user_resource_id where applicable, otherwise
          // 'unknown' can be used if the user is unauthenticated
});

analytics.setGroup('organization', organizationId);
analytics.setGroup('workspace', workspaceId);
```

### Global Event Properties

The following event properties should be setup for all events:

| Property Name | Description | Source |
| --- | --- | --- |
| `user_resource_id` | | |
| `account_resource_id` | | |
| `workspace_id` | | |

### Security & Privacy Guidance

The following configuration options meet infosec's requirements for a 3rd party analytics vendor as agreed in the [Security Risks and Controls](../security-risks-and-controls.md) section.

| Setting | Recommendation | Why |
| --- | --- | --- |
| `attribution` | `false` | Functionality not required |
| `fileDownloads` | `false` | Risk of disclosing customer data |
| `formInteractions` | `false` | Functionality not required |
| `trackHistoryChanges` | `pathOnly` | Limited functionality required |
| `serverUrl` | dynamic | We leverage a proxy service within our domain |
| `SafeEventPlugin` | required | Strips event properties that are known to risk sending data unauthorized to a 3rd party system |

### Where to Initialize

For web apps: Call `analytics.init()` in your root application bootstrap (before any UI renders or routes mount).

### After Initialization

Once the SDK is initialized, you can:

- Call `analytics.track()` in the app
- Allow libraries and microfrontends to emit events via the shared global instance
- Monitor outbound events via browser devtools or the Amplitude Debugger
