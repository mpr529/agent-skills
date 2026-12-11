# TypeScript Node CLI

A CLI, script, or GitHub Action runs under Node with no browser and no host. It initializes `AmplitudeCLIProvider` itself and must flush before the process exits or buffered events are lost.

## Install

```bash
pnpm install @workiva/analytics
```

## Register the provider early in the entrypoint

```ts
import { AmplitudeCLIProvider } from '@workiva/analytics/cli-sdk';

const apiKey = process.env.AMPLITUDE_API_KEY;
if (apiKey) {
  // logLevel is Amplitude's numeric LogLevel enum; 1 = Error.
  new AmplitudeCLIProvider({ apiKey, appName: 'JiraAgentGHA', logLevel: 1 as never }).register();
}
```

`appName` is added to every event's properties by the provider. Read the API key from the environment; never commit it.

## Emit events

```ts
import { analytics } from '@workiva/analytics';

analytics.track('Run Export');

analytics.track({
  event_type: 'Run Export',
  event_properties: { format: 'csv', result: 'success' },
});
```

## Flush before exit

```ts
await analytics.flush();
```

Call this at the end of the command, including on error paths, or events buffered in the process are dropped.
