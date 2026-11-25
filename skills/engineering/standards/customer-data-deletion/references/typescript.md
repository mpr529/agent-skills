# TypeScript: `@workiva/platform-lifecycle`

Source: [Workiva/platform-ts-lifecycle](https://github.com/Workiva/platform-ts-lifecycle). It is the Node.js equivalent of the Go `Workiva/lifecycle` library, built on `kafkajs`, and proven against platform-spec's `WorkspaceDeletionSpec` (capability `lifecycle.consume`). Read the package source if anything below disagrees with the version you installed.

## Contents
- [Dependency](#dependency)
- [What the library does for you](#what-the-library-does-for-you)
- [Handler](#handler)
- [Long-running deletes](#long-running-deletes)
- [Wiring](#wiring)
- [workiva.yml](#workivayml)
- [Tests](#tests)

## Dependency

Requires Node 24. Install from Workiva's Artifactory npm registry (`https://workivaeast.jfrog.io/workivaeast/api/npm/npm-prod/`):

```sh
pnpm add @workiva/platform-lifecycle
```

It brings in `kafkajs` and `@bufbuild/protobuf`, and ships its own generated `LifecycleDomainEvent` and `LifecycleOperationEvent` types (Workiva publishes no TypeScript events-idl, GES, or IAM package). Don't add a second Kafka client for this.

## What the library does for you

`new LifecycleConsumer({ groupId, handler, kafka, publisher, source })`:
- Subscribes to `workiva.lifecycle.v1.lifecycle-domain-event` with the given consumer group.
- Validates each event: the type must be `com.workiva.lifecycle.workspace.delete` or `com.workiva.lifecycle.organization.delete`, the org ID is required, and the workspace ID for workspace events.
- For non-dry runs, runs the identity-services safety check (workspace inactive, no memberships) with the service's IAM token.
- Calls one of the four handler methods, and keeps heartbeating to Kafka while the handler runs.
- Commits every record, like Go. An event is never redelivered, whatever the handler does.
- **Unlike Go and Java, it answers refusals itself:** a workspace delete refused by the safety check gets FAILED with the reason, using the `publisher` you pass, and your handler isn't called. Pass `reportRefusals: false` to match Go, which publishes nothing.

Your handler publishes COMPLETE or FAILED on every path. The library only answers refusals.

```ts
interface LifecycleHandler {
  deleteWorkspace(event: LifecycleDomainEvent, context: HandlerContext): Promise<void>;
  deleteWorkspaceDryRun(event: LifecycleDomainEvent, context: HandlerContext): Promise<void>;
  deleteOrganization(event: LifecycleDomainEvent, context: HandlerContext): Promise<void>;
  deleteOrganizationDryRun(event: LifecycleDomainEvent, context: HandlerContext): Promise<void>;
}
// HandlerContext: { signal: AbortSignal (aborted on stop), logger, heartbeat }
```

Building the response: `completeEvent(event, { source, entitiesAffected, details })`, `failedEvent(event, { source, errors })`, `queuedEvent(...)` and `startedEvent(...)`, or the Go-style `LifecycleOperationEventBuilder(event)`. They copy the correlation ID (as the operation ID), tenant, performer and dry-run flag from the domain event. `summarize(event)` returns `{ type, correlationId, organizationId, workspaceId, ... }` for logging.

## Handler

Keep the handler thin and put the delete and count logic in the service's data layer:

```ts
import {
  completeEvent, failedEvent, summarize,
  type HandlerContext, type LifecycleDomainEvent, type LifecycleHandler, type OperationEventPublisher,
} from '@workiva/platform-lifecycle';

const SOURCE = 'com.workiva.my-service';

export interface WorkspaceStore {
  deleteWorkspaceData(orgId: string, workspaceId: string): Promise<number>; // idempotent: already deleted -> 0
  countWorkspaceData(orgId: string, workspaceId: string): Promise<number>;  // same selection, no writes
}

export class MyLifecycleHandler implements LifecycleHandler {
  constructor(private readonly store: WorkspaceStore, private readonly publisher: OperationEventPublisher) {}

  deleteWorkspace(e: LifecycleDomainEvent, ctx: HandlerContext) {
    return this.workspace(e, ctx, 'delete', (o, w) => this.store.deleteWorkspaceData(o, w));
  }

  deleteWorkspaceDryRun(e: LifecycleDomainEvent, ctx: HandlerContext) {
    return this.workspace(e, ctx, 'count', (o, w) => this.store.countWorkspaceData(o, w));
  }

  // Organization deletion is out of scope for now: it runs only after every
  // workspace in the org has been deleted, and no service participates in it yet.
  async deleteOrganization(e: LifecycleDomainEvent, ctx: HandlerContext) {
    ctx.logger.info('lifecycle: organization deletion not implemented; ignoring event', { ...summarize(e), action: 'delete' });
  }

  async deleteOrganizationDryRun(e: LifecycleDomainEvent, ctx: HandlerContext) {
    ctx.logger.info('lifecycle: organization deletion not implemented; ignoring event', { ...summarize(e), action: 'count' });
  }

  private async workspace(e: LifecycleDomainEvent, ctx: HandlerContext, action: string,
    run: (orgId: string, workspaceId: string) => Promise<number>) {
    const fields = { ...summarize(e), action };
    ctx.logger.info('lifecycle: received workspace deletion event', fields);
    let entitiesAffected: number;
    try {
      entitiesAffected = await run(fields.organizationId, fields.workspaceId);
    } catch (error) {
      ctx.logger.error('lifecycle: workspace deletion failed', { ...fields, error });
      await this.publisher.send(failedEvent(e, { source: SOURCE, errors: [error] }));
      return;
    }
    ctx.logger.info('lifecycle: workspace deletion handled', { ...fields, entitiesAffected });
    await this.publisher.send(completeEvent(e, { source: SOURCE, entitiesAffected }));
  }
}
```

For per-type counts pass `details: { documents: n1, comments: n2 }` to `completeEvent`.

If the service keeps Workiva-owned or shared data under a known org or workspace ID, check for it first, compare case-insensitively, and publish `failedEvent` with a reason instead of deleting.

Downstream calls made during deletion need the service's identity, built from the event (`correlationId`, `event.context?.log?.performer`) with whatever service-token helper the repo already has.

## Long-running deletes

kafkajs runs the handler inside `eachMessage`; work that takes minutes risks the session timeout even with heartbeats, and blocks the partition. When the service has a job system, deletion runs in the recurring job described in [database-safety.md](database-safety.md#the-recurring-deletion-job); this is the TypeScript side of it:

1. In the handler, record the request with `domainEventToJson(e)`.
2. Publish `queuedEvent(e, { source: SOURCE })` and return. If recording fails, publish FAILED.
3. At the start of each run, for a non-dry-run request, ask identity-services again with an `HttpIdentityClient` configured like the consumer's (inject an `IdentityClient` for tests): `await client.workspaceIsInactive(orgId, workspaceId)` and `await client.workspaceHasMembers(orgId, workspaceId)`. If either call throws, skip the run without deleting; it counts as a run without progress. If the workspace is no longer inactive or has members, publish `failedEvent` with a fixed reason and what was deleted so far, and finish the request.
4. Do one bounded slice of the delete or count. When it's finished, rebuild the event with `domainEventFromJson(...)` and publish `completeEvent` (total count) or `failedEvent`, so the operation ID matches. Pass `startTime` to keep the original start time.
5. Make the job idempotent: retries and duplicate events must be safe.

Respect `ctx.signal`: when the consumer is stopping, stop work and either hand off or publish FAILED.

## Wiring

Start it where the service starts its other background consumers. Gate it behind config, and skip it locally and in tests:

```ts
import { LifecycleConsumer, LifecycleProducer } from '@workiva/platform-lifecycle';

export async function startLifecycleConsumer(store: WorkspaceStore) {
  if (process.env.ENABLE_LIFECYCLE_CONSUMER !== 'true') return undefined;
  const kafka = { kafkaUser: 'my-service-ges-ts-user' }; // the Kafka user declared in workiva.yml
  const producer = new LifecycleProducer({ kafka });
  const consumer = new LifecycleConsumer({
    groupId: 'my-service', // stable group ID: each event is handled by one pod
    kafka,
    publisher: producer,   // lets the library answer refusals with FAILED
    source: 'com.workiva.my-service',
    handler: new MyLifecycleHandler(store, producer),
  });
  await consumer.start();
  return async () => { await consumer.stop(); await producer.disconnect(); }; // call on shutdown
}
```

Configuration (all defaulted inside a cluster):

| Setting | Source |
|---|---|
| Kafka TLS files | `/run/secrets/kafka/ges/<kafkaUser>/user.{crt,key}` |
| Kafka brokers | `KAFKA_GES_ADDR` |
| Skip TLS locally (never set in deployed environments) | `GES_SKIP_TLS` |
| identity-services base URL | `IDENTITY_SERVICES_URL`, else the in-cluster address |
| Service token secret | `WORKIVA_SECRET_PATH` (default `/run/secrets/workiva/servicetoken/default/`, mounted by `serviceToken: enabled`) |
| IAM token endpoint outside a cluster | `IAM_HOST` |
| Answer source and cluster | `WORKIVA_SERVICE_NAME`, `WORKIVA_CLUSTER_NAME` |

## workiva.yml

Add these under the service entry. If the service already has a GES user, append the ACLs to it.

```yaml
    serviceToken:
      enabled: true          # identity-services safety check needs an IAM service token
    kafka:
      global:
        workiva.lifecycle.v1.lifecycle-domain-event: Read
        workiva.lifecycle.v1.lifecycle-operation-event: Write
      users:
        my-service-ges-ts-user:
          authentication:
            type: tls
          authorization:
            type: simple
            acls:
              - host: "*"
                type: allow
                operation: Read
                resource:
                  name: workiva.lifecycle.v1.lifecycle-domain-event
                  patternType: literal
                  type: topic
              - host: "*"
                type: allow
                operation: Write
                resource:
                  name: workiva.lifecycle.v1.lifecycle-operation-event
                  patternType: literal
                  type: topic
              - host: "*"
                type: allow
                operation: Read
                resource:
                  name: my-service       # the exact groupId passed to LifecycleConsumer
                  patternType: literal
                  type: group
```

The group ACL must name the consumer group ID exactly as passed to `LifecycleConsumer`. Unlike the JVM GES client, which prefixes group IDs with `group.`, kafkajs uses the ID as given, so a `group.` prefix ACL doesn't match it. If the service's Kafka user already has a group ACL that covers this ID, reuse it.

The library starts a new consumer group at the newest offset (`fromBeginning` defaults to `false`), so enabling the consumer doesn't replay retained lifecycle events. Leave `fromBeginning` unset: `true` replays every retained deletion event the first time the consumer is enabled.

Add the enable flag to each environment's config, matching the repo's convention. Leave it off locally.

## Tests

Use a publisher that records events, and assert on them:

```ts
class RecordingPublisher implements OperationEventPublisher {
  readonly events: LifecycleOperationEvent[] = [];
  async send(event: LifecycleOperationEvent) { this.events.push(event); }
}

it('publishes FAILED when the delete fails', async () => {
  const publisher = new RecordingPublisher();
  const handler = new MyLifecycleHandler(failingStore(new Error('boom')), publisher);

  await handler.deleteWorkspace(createDomainEvent({ organizationId: 'org-1', workspaceId: 'ws-1', correlationId: 'c-1' }), ctx);

  expect(publisher.events).toHaveLength(1);
  expect(publisher.events[0].context?.state).toBe(WorkivaOperationContext_State.WORKIVA_OPERATION_FAILED);
  expect(publisher.events[0].data?.errors[0].message).toBe('boom');
});
```

`createDomainEvent({...})` builds test events (set the dry-run flag for dry runs). Build `ctx` with `new AbortController().signal`, `silentLogger` and a no-op `heartbeat`.

Cover: success, failure, dry run (assert the store's delete wasn't called), no data (COMPLETE with 0), a repeat delete returning 0, and the organization methods (nothing deleted or published).
