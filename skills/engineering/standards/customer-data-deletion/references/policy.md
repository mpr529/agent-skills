# Customer Data Deletion policy and event contract

Authoritative policy: [Customer Data Deletion (ARCH wiki)](https://wiki.atl.workiva.net/spaces/ARCH/pages/354222514/Customer+Data+Deletion). The summary below comes from the [Go](https://github.com/Workiva/lifecycle) and [Java](https://github.com/Workiva/platform-sdk-java/tree/master/platform-lifecycle) library READMEs. If the wiki and this summary disagree, the wiki wins.

Operating procedure (how SSE runs and monitors a deletion through Support Viewer): [Data Deletion @ Workiva](https://sandbox.wdesk.com/a/QWNjb3VudB82NzE5NTMwMjcyOTQ4MjI0/doc/bae22f154ef54d3a9e2cd79f42877d72).

## How deletions run today

- Deletions are submitted manually by SSE with the Support Viewer action **Submit Delete Workspace or Organization Lifecycle Event to GES**, as a dry run first and then for real with secondary approval. Long term they'll be triggered automatically when a customer churns.
- The workspace must have all members removed and be archived (inactive).
- Results are monitored on the Support Viewer **Data Viewer** page (**Lifecycle Domain Events Produced**, filtered by workspace ID, then the correlation ID). SSE expects at least one operation event per participating service, showing performer, status, and affected count. A service that never publishes looks like a stuck deletion.
- Organization deletion happens only after all of the org's workspaces have been deleted, and doesn't iterate them. No services currently participate in it, which is why this skill implements workspace deletion only.

## Ownership

Responsibility for deleting the data in a datastore belongs to the team in its owner tag (`wk.cat.maintainer`). If there's no owner tag, it belongs to the team that provisioned the resource.

## MUST

All teams that store customer data must:

1. **Know the tenancy of every piece of data they store:** owned by Workiva, by a workspace, by an organization, or (in future) by an MSP. They must know this without decrypting BYOK-encrypted data.
2. **Listen to, act on, and respond to** the lifecycle events published by identity-services:
   - Listen: subscribe to the lifecycle domain event stream.
   - Act: delete the tenant's data, or dry-run count it, without undue delay.
   - Respond: publish lifecycle operation events with the result.
3. **Verify against a trusted source** that the workspace or org is safe to delete. It must be deactivated and have no members, as reported by identity-services. The libraries' default validators do this.
4. **Delete within 180 days** of notification, and confirm the deletion.

## SHOULD

1. Log when a deletion event is received and when it's processed.
2. Process deletes during maintenance windows, continuing across windows if needed.
3. Have automated tests showing the delete can handle production-scale data without degrading the primary service.
4. Provide support tools to check the status of a workspace deletion, and to show what a deletion would include (an analysis or dry run).
5. Avoid distributed transactions across systems.
6. Expect duplicate deletion events.

## Under consideration

- Register datastores with a data catalog.
- Register expected completion events with support-viewer-service.

## Event contract

| | Value |
|---|---|
| Inbound topic | `workiva.lifecycle.v1.lifecycle-domain-event` |
| Inbound message | `com.workiva.lifecycle.v1.LifecycleDomainEvent` (`context`: `WorkivaEventContext`, `data`: `Lifecycle`) |
| Event types | `com.workiva.lifecycle.workspace.delete`, `com.workiva.lifecycle.organization.delete` |
| Dry run | `data.dryRun == true`. Count, don't delete. Identity validation is skipped. |
| Outbound topic | `workiva.lifecycle.v1.lifecycle-operation-event` |
| Outbound message | `com.workiva.lifecycle.v1.LifecycleOperationEvent` (`context`: `WorkivaOperationContext`, `data`: `Result` with `entitiesAffected`, `details`, `errors`, `lifecycle`) |
| Operation ID | The domain event's `correlationId`. The libraries' builders set it. |
| States | `QUEUED` / `STARTED` / `ACKNOWLEDGED` (in progress), `COMPLETE`, `FAILED`, `CANCELLED` |

Proto definitions: [events-idl `domains/lifecycle/proto/v1`](https://github.com/Workiva/events-idl/tree/master/domains/lifecycle/proto/v1).

At minimum, emit an operation event when the operation completes or fails. In-progress events are optional, but useful for queued work.

## Example implementations

- Go: [comments-service `server/support/lifecycle_handler.go`](https://github.com/Workiva/comments-service/blob/master/server/support/lifecycle_handler.go). Workspace-scoped deletion. (It answers org events with a no-data COMPLETE; this skill leaves org events unanswered instead.)
- Java: [w-annotations-service `common/lifecycle/`](https://github.com/Workiva/w-annotations-service/tree/master/src/main/java/com/workiva/annotations/common/lifecycle). A shared handler base class with per-resource handlers, a `DefaultConsumer` subscriber, and a `DefaultProducer` in Guice.
- Other users of the libraries can be found with a code search for `consumer.Handler` + `github.com/Workiva/lifecycle` (Go) or `implements LifecycleEventHandler` (JVM).
