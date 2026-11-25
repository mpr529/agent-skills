# Python: `w-platform-lifecycle`

Source: [Workiva/platform-python-lifecycle](https://github.com/Workiva/platform-python-lifecycle), import name `workiva_platform_lifecycle`. It is the Python equivalent of the Go `Workiva/lifecycle` library and is proven against platform-spec's `WorkspaceDeletionSpec` (capability `lifecycle.consume`). Read the package source if anything below disagrees with the version you installed.

## Contents
- [Dependency](#dependency)
- [What the library does for you](#what-the-library-does-for-you)
- [Handler](#handler)
- [Long-running deletes](#long-running-deletes)
- [Wiring](#wiring)
- [workiva.yml](#workivayml)
- [Tests](#tests)

## Dependency

Requires Python 3.13 or later (as do `w-platform-ges` and `w-platform-iam`). Install from Workiva's Artifactory like the other platform Python libraries:

```text
# requirements.txt
w-platform-lifecycle>=0.1.0,<1.0
```

This brings in `w-platform-ges` (Kafka), `w-platform-iam` (the service token), `events-idl-python` (generated `LifecycleDomainEvent` and `LifecycleOperationEvent` types) and `httpx2`. Imports you'll use:

```python
from workiva_platform_lifecycle import (
    LifecycleConsumer,
    LifecycleDomainEvent,
    LifecycleProducer,
    Publisher,
    complete_event,
    failed_event,
    queued_event,
)
```

## What the library does for you

`LifecycleConsumer(handler, group_id, *, publisher, source, k8s_user)`:
- Subscribes to `workiva.lifecycle.v1.lifecycle-domain-event` with the given consumer group, through GES.
- Validates each event: the type must be `com.workiva.lifecycle.workspace.delete` or `com.workiva.lifecycle.organization.delete`, the org ID is required, and the workspace ID for workspace events. Invalid events are logged and dropped.
- For non-dry runs, runs the identity-services safety check (workspace inactive, no memberships) with the service's IAM token.
- Dispatches to one of the four handler methods.
- **Unlike Go and Java, it answers some cases itself**, using the `publisher` you pass:
  - A workspace delete refused by the safety check gets FAILED with the reason, and your handler isn't called. Pass `report_refusals=False` to match Go, which publishes nothing.
  - A workspace handler that raises without having published a terminal event gets FAILED with the exception.
- Never stops consuming on a bad message or handler exception. The offset is committed either way and the event is not redelivered.

Your handler still publishes COMPLETE or FAILED on every normal path. The library only covers refusals and unhandled exceptions.

The handler protocol (`LifecycleEventHandler`); each method takes the event and returns `None`:

```python
class LifecycleEventHandler(Protocol):
    def delete_workspace(self, event: LifecycleDomainEvent) -> None: ...
    def delete_workspace_dry_run(self, event: LifecycleDomainEvent) -> None: ...
    def delete_organization(self, event: LifecycleDomainEvent) -> None: ...
    def delete_organization_dry_run(self, event: LifecycleDomainEvent) -> None: ...
```

Building the response: `complete_event(event, count, source=..., details=...)`, `failed_event(event, exc, source=...)`, `queued_event(...)` and `started_event(...)` wrap `LifecycleOperationEventBuilder(domain_event)`. The builder copies the correlation ID (as the operation ID), type, org, workspace, performer and dry-run flag from the domain event, and has `with_state`, `with_entities_affected`, `with_details`, `with_errors`, `with_progress`, `with_source`, `with_start_time` and `build()`.

## Handler

Keep the handler thin and put the delete and count logic in the service's data layer:

```python
import logging

from workiva_platform_lifecycle import LifecycleDomainEvent, Publisher, complete_event, failed_event

EVENT_SOURCE = "com.workiva.my-service"
log = logging.getLogger(__name__)


class MyLifecycleHandler:
    def __init__(self, store, publisher: Publisher):
        self.store = store  # the service's existing data layer
        self.publisher = publisher

    def delete_workspace(self, event: LifecycleDomainEvent) -> None:
        self._workspace(event, "delete", self.store.delete_workspace_data)

    def delete_workspace_dry_run(self, event: LifecycleDomainEvent) -> None:
        self._workspace(event, "count", self.store.count_workspace_data)  # same selection, no writes

    # Organization deletion is out of scope for now: it runs only after every
    # workspace in the org has been deleted, and no service participates in it yet.
    def delete_organization(self, event: LifecycleDomainEvent) -> None:
        self._org_not_handled(event, "delete")

    def delete_organization_dry_run(self, event: LifecycleDomainEvent) -> None:
        self._org_not_handled(event, "count")

    def _workspace(self, event: LifecycleDomainEvent, action: str, run) -> None:
        ctx = event.context
        fields = {"orgId": ctx.organization_id, "workspaceId": ctx.workspace_id,
                  "action": action, "correlationId": ctx.correlation_id}
        log.info("lifecycle: received workspace deletion event", extra=fields)
        try:
            count = run(ctx.organization_id, ctx.workspace_id)  # idempotent: already deleted -> 0
        except Exception as exc:
            log.exception("lifecycle: workspace deletion failed", extra=fields)
            self.publisher.send_message(failed_event(event, exc, source=EVENT_SOURCE))
            return
        log.info("lifecycle: workspace deletion handled", extra={**fields, "entitiesAffected": count})
        self.publisher.send_message(complete_event(event, count, source=EVENT_SOURCE))

    def _org_not_handled(self, event: LifecycleDomainEvent, action: str) -> None:
        log.info("lifecycle: organization deletion not implemented; ignoring event",
                 extra={"orgId": event.context.organization_id, "action": action,
                        "correlationId": event.context.correlation_id})
```

For per-type counts pass `details={"documents": n1, "comments": n2}` to `complete_event`.

If the service keeps Workiva-owned or shared data under a known org or workspace ID, check for it first, compare case-insensitively, and publish `failed_event` with a reason instead of deleting.

The handler runs on the consumer's thread, one event at a time. An asyncio service can bridge into its own code with `asyncio.run_coroutine_threadsafe(coro, loop).result()`. Downstream calls made during deletion need the service's identity, built from the event (`event.context.correlation_id`, `event.context.log.performer`) with whatever service-token helper the repo already has.

## Long-running deletes

When the service has a job system, deletion runs in the recurring job described in [database-safety.md](database-safety.md#the-recurring-deletion-job); this is the Python side of it:

1. In the handler, record the request with the serialized event (`event.SerializeToString()`).
2. Publish `queued_event(event, source=EVENT_SOURCE)` and return. If recording fails, publish FAILED.
3. At the start of each run, for a non-dry-run request, ask identity-services again. `DefaultValidator.validate` raises `SafetyCheckError` both for a refusal and when identity-services can't be reached, so call the identity client directly to tell them apart: `client.workspace_is_inactive(org_id, workspace_id)` and `client.workspace_has_members(org_id, workspace_id)` on an `HttpIdentityClient()` (inject an `IdentityClient` for tests). If either call raises, skip the run without deleting; it counts as a run without progress. If the workspace is no longer inactive or has members, publish `failed_event` with a fixed reason and what was deleted so far, and finish the request.
4. Do one bounded slice of the delete or count. When it's finished, parse the original event and publish `complete_event` (total count) or `failed_event`, so the operation ID matches. Use `LifecycleOperationEventBuilder(event).with_start_time(...)` to keep the original start time.
5. Make the job idempotent: retries and duplicate events must be safe.

## Wiring

Start it where the service starts its other background workers. Gate it behind config, and skip it locally and in tests:

```python
import os

from workiva_platform_lifecycle import LifecycleConsumer, LifecycleProducer

GES_KAFKA_USER = "my-service-ges-python-user"  # the Kafka user declared in workiva.yml


def start_lifecycle_consumer(store) -> LifecycleConsumer | None:
    if os.environ.get("ENABLE_LIFECYCLE_CONSUMER", "").lower() != "true":
        return None
    producer = LifecycleProducer(k8s_user=GES_KAFKA_USER)
    consumer = LifecycleConsumer(
        MyLifecycleHandler(store, producer),
        "my-service",          # stable group ID: each event is handled by one pod
        publisher=producer,    # lets the library answer refusals and unhandled errors with FAILED
        source=EVENT_SOURCE,
        k8s_user=GES_KAFKA_USER,
    )
    consumer.start()  # daemon thread; consumer.run() blocks instead
    return consumer

# on shutdown: consumer.shutdown(timeout=10); producer.close()
```

Configuration:

| Setting | Where | Default |
|---|---|---|
| identity-services base URL | `HttpIdentityClient(base_url=...)`, else `IDENTITY_SERVICES_URL` | `http://identity-services.workiva:8080/s/identity/api/v1` |
| IAM host for the service token | `IAM_HOST` (read by w-platform-iam) | `http://iam-service.workiva:8080` |
| Service token credentials | `WORKIVA_SECRET_PATH` (read by w-platform-iam) | mounted by `serviceToken: enabled` |
| Kafka brokers and TLS | `k8s_user`, `servers`, `use_ssl` on the consumer and producer | on a cluster, `ges-kafka:9071` with the Kafka user's TLS files |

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
        my-service-ges-python-user:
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
                  name: my-service       # the exact group ID passed to LifecycleConsumer
                  patternType: literal
                  type: group
```

The group ACL must name the consumer group ID exactly as passed to `LifecycleConsumer`. Unlike the JVM GES client, which prefixes group IDs with `group.`, Python GES uses the ID as given, so a `group.` prefix ACL doesn't match it. If the service's Kafka user already has a group ACL that covers this ID, reuse it.

The library starts new groups at the latest offset, so enabling the consumer doesn't replay retained events. Pass `config_overrides={"auto.offset.reset": "latest"}` anyway to make it explicit in the service.

Add the enable flag to each environment's config, matching the repo's convention. Leave it off locally.

## Tests

Pass a fake publisher that records events, and assert on them:

```python
class RecordingPublisher:
    def __init__(self):
        self.events = []

    def send_message(self, event):
        self.events.append(event)


def test_delete_failure_publishes_failed():
    publisher = RecordingPublisher()
    MyLifecycleHandler(FailingStore("boom"), publisher).delete_workspace(workspace_event("org-1", "ws-1"))
    [event] = publisher.events
    assert event.context.state == FAILED
    assert event.data.errors[0].message == "boom"
```

Build events with `LifecycleDomainEvent(context=WorkivaEventContext(type=WORKSPACE_DELETE_EVENT_TYPE, organization_id=..., workspace_id=..., correlation_id=...))`, and set `event.data.dry_run = True` for a dry run. `LifecycleConsumer.handle_message` / `handle_event` drive the whole consume path, including the safety check, without Kafka.

Cover: success, failure, dry run (assert the store's delete wasn't called), no data (COMPLETE with 0), a repeat delete returning 0, and the organization methods (nothing deleted or published).
