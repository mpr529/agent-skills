# Go: `github.com/Workiva/lifecycle`

Source: [Workiva/lifecycle](https://github.com/Workiva/lifecycle). Read the package source if anything below disagrees with the version you pulled. The README examples are stale: they use `WORKIVA_OPERATION_COMPLETED`, which doesn't exist, and an undeclared `opBuilder`.

## Contents
- [Dependency](#dependency)
- [What the library does for you](#what-the-library-does-for-you)
- [Handler](#handler)
- [Long-running deletes](#long-running-deletes)
- [Wiring](#wiring)
- [workiva.yml](#workivayml)
- [Tests](#tests)

## Dependency

Don't take `@latest` blindly: each lifecycle tag raises its minimum `platform`, which can drag `go-auth`, gRPC, `app_intelligence_go` and others along. Lifecycle's Go source has been identical from v1.0.229 to v1.0.337, so pick the newest tag whose `go.mod` the repo's existing `platform` satisfies (read each candidate with `go mod download -json github.com/Workiva/lifecycle@<tag>`). Tags before v1.0.83 import `platform/ges/consumer`, which newer platforms dropped. One exception: require `github.com/Workiva/platform` v1.4.507 or later. Older versions commit every polled offset on a rebalance, so deletion events queued behind the one being handled can be skipped and never answered. If the repo is below v1.4.507, upgrade `platform` to exactly v1.4.507 and list the modules it moves in the PR.

```sh
go get github.com/Workiva/lifecycle@<tag> github.com/Workiva/platform@v1.4.507   # platform only if the repo is older
go mod tidy
```

This brings in `github.com/Workiva/events-idl-go/v2` (generated protos) and `github.com/Workiva/platform` (GES client). Imports you'll use:

```go
import (
	common "github.com/Workiva/events-idl-go/v2/eventspb/common/proto/v0"
	lifecycle "github.com/Workiva/events-idl-go/v2/eventspb/lifecycle/proto/v1"
	"github.com/Workiva/lifecycle/lifecycle/consumer"
	lcevents "github.com/Workiva/lifecycle/lifecycle/events"
	"github.com/Workiva/lifecycle/lifecycle/producer"
	"github.com/Workiva/platform/ges"
)
```

## What the library does for you

`consumer.NewLifecycleConsumer(kafkaUser, groupID, handler)`:
- Subscribes to `workiva.lifecycle.v1.lifecycle-domain-event` with the given consumer group.
- Unmarshals each `LifecycleDomainEvent`.
- Validates it with `consumer.DefaultValidator`:
  - The type must be `com.workiva.lifecycle.workspace.delete` or `com.workiva.lifecycle.organization.delete`.
  - The org ID is required, and the workspace ID is required for workspace events.
  - For non-dry runs, identity-services is called to check that the workspace or org is inactive and has no members.
- Dispatches to one of the four `consumer.Handler` methods.
- Recovers panics and logs errors.

The library does **not** publish anything for you, and an error returned from your handler is only logged. The message is still consumed. Your handler must publish the result itself.

```go
type Handler interface {
	DeleteWorkspace(ctx context.Context, event *lifecycle.LifecycleDomainEvent) (bool, error)
	DeleteWorkspaceDryRun(ctx context.Context, event *lifecycle.LifecycleDomainEvent) (bool, error)
	DeleteOrganization(ctx context.Context, event *lifecycle.LifecycleDomainEvent) (bool, error)
	DeleteOrganizationDryRun(ctx context.Context, event *lifecycle.LifecycleDomainEvent) (bool, error)
}
```

Builder for the response (`lcevents.NewLifecycleOperationEventBuilder(domainEvent)`). It copies the org, workspace, user, and correlation ID (as the operation ID) and the dry-run flag from the domain event. Methods:
- `WithStatus(common.WorkivaOperationContext_State)`. Values include `WORKIVA_OPERATION_COMPLETE`, `WORKIVA_OPERATION_FAILED`, `WORKIVA_OPERATION_QUEUED`, and `WORKIVA_OPERATION_STARTED`.
- `WithEntitiesAffected(int32)`
- `WithDetails(map[string]*common.WorkivaEventContext_Attribute)`
- `WithErrors([]*lifecycle.Error)`
- `WithSource("com.workiva.<service>")`
- `WithProgress(int32)`
- `Build()`

## Handler

Keep the handler thin and depend on small interfaces, so it's trivially testable:

```go
package lifecycle // or support, ges, etc. - follow the repo's layout

const eventSource = "com.workiva.my-service"

// Store is satisfied by the service's existing data layer.
type Store interface {
	DeleteWorkspaceData(ctx context.Context, orgID, workspaceID string) (int, error)
	CountWorkspaceData(ctx context.Context, orgID, workspaceID string) (int, error)
}

// Publisher is satisfied by *producer.Producer.
type Publisher interface {
	SendMessage(ctx context.Context, event *lifecycle.LifecycleOperationEvent) error
}

var _ consumer.Handler = (*Handler)(nil)

type Handler struct {
	store     Store
	publisher Publisher
}

func NewHandler(store Store, publisher Publisher) *Handler {
	return &Handler{store: store, publisher: publisher}
}

func (h *Handler) DeleteWorkspace(ctx context.Context, e *lifecycle.LifecycleDomainEvent) (bool, error) {
	return h.workspace(ctx, e, "delete", h.store.DeleteWorkspaceData)
}

func (h *Handler) DeleteWorkspaceDryRun(ctx context.Context, e *lifecycle.LifecycleDomainEvent) (bool, error) {
	return h.workspace(ctx, e, "count", h.store.CountWorkspaceData)
}

// Organization deletion is out of scope for now: it runs only after every
// workspace in the org has been deleted, and no service participates in it yet.
func (h *Handler) DeleteOrganization(ctx context.Context, e *lifecycle.LifecycleDomainEvent) (bool, error) {
	return h.orgNotHandled(e, "delete")
}

func (h *Handler) DeleteOrganizationDryRun(ctx context.Context, e *lifecycle.LifecycleDomainEvent) (bool, error) {
	return h.orgNotHandled(e, "count")
}

func (h *Handler) workspace(ctx context.Context, e *lifecycle.LifecycleDomainEvent, action string,
	run func(ctx context.Context, orgID, workspaceID string) (int, error)) (bool, error) {
	orgID, wsID := e.GetContext().GetOrganizationId(), e.GetContext().GetWorkspaceId()
	log := logger.WithFields(logrus.Fields{
		"orgId": orgID, "workspaceId": wsID, "action": action,
		"correlationId": e.GetContext().GetCorrelationId(),
	})
	log.Info("lifecycle: received workspace deletion event")

	n, err := run(ctx, orgID, wsID)
	if err != nil {
		log.WithError(err).Error("lifecycle: workspace deletion failed")
		h.publishBestEffort(ctx, e, common.WorkivaOperationContext_WORKIVA_OPERATION_FAILED, 0, err)
		return false, err
	}
	log.WithField("entitiesAffected", n).Info("lifecycle: workspace deletion handled")
	if err := h.publish(ctx, e, common.WorkivaOperationContext_WORKIVA_OPERATION_COMPLETE, n, nil); err != nil {
		return false, err
	}
	return true, nil
}

func (h *Handler) orgNotHandled(e *lifecycle.LifecycleDomainEvent, action string) (bool, error) {
	logger.WithFields(logrus.Fields{
		"orgId": e.GetContext().GetOrganizationId(), "action": action,
		"correlationId": e.GetContext().GetCorrelationId(),
	}).Info("lifecycle: organization deletion not implemented; ignoring event")
	return false, nil
}

func (h *Handler) publish(ctx context.Context, e *lifecycle.LifecycleDomainEvent,
	state common.WorkivaOperationContext_State, n int, opErr error) error {
	b := lcevents.NewLifecycleOperationEventBuilder(e).
		WithStatus(state).
		WithEntitiesAffected(int32(n)).
		WithSource(eventSource)
	if opErr != nil {
		b = b.WithErrors([]*lifecycle.Error{{Message: opErr.Error()}})
	}
	return h.publisher.SendMessage(ctx, b.Build())
}

// On the error path the operation error is the one worth returning.
func (h *Handler) publishBestEffort(ctx context.Context, e *lifecycle.LifecycleDomainEvent,
	state common.WorkivaOperationContext_State, n int, opErr error) {
	if err := h.publish(ctx, e, state, n, opErr); err != nil {
		logger.WithError(err).Error("lifecycle: failed to publish operation event")
	}
}
```

If the service keeps Workiva-owned or shared data under a known org ID, check for it first, compare case-insensitively, and publish FAILED with a reason instead of deleting.

Downstream calls made during deletion need a context carrying the service's identity. Build it from the event (`e.GetContext().GetCorrelationId()`, `e.GetContext().GetLog().GetPerformer()`) using whatever background or service-token context helper the repo already has. The performer's org may differ from the target org.

## Long-running deletes

When the service has a job system, deletion runs in the recurring job described in [database-safety.md](database-safety.md#the-recurring-deletion-job); this is the Go side of it:

1. In the handler, record the request (the request table, or the service's existing work queue). Include the serialized `LifecycleDomainEvent`, or at least the org ID, workspace ID, correlation ID, and dry-run flag.
2. Publish `WORKIVA_OPERATION_QUEUED` and return. If enqueueing fails, publish FAILED.
3. At the start of each run, for a non-dry-run request, re-run the safety check on the stored event: `ok, err := consumer.NewDefaultValidator().Validate(ctx, originalEvent)` (inject a `consumer.Validator` so tests can stub it). If `err != nil`, skip the run without deleting; it counts as a run without progress. If `!ok`, publish FAILED with a fixed reason ("workspace is no longer inactive or has members") and what was deleted so far, and finish the request.
4. Do one bounded slice of the delete or count. When it's finished, rebuild the operation event with `NewLifecycleOperationEventBuilder(originalEvent)` so the operation ID matches, and publish COMPLETE (with the total count) or FAILED.
5. Make the task idempotent: retries and duplicate events must be safe.

Session settings (`foreign_key_checks`, trigger guards, isolation, timeouts) go on a connection from `db.Conn(ctx)`, reset in a `defer` before `conn.Close()`; `*sql.DB` may run each statement on a different pooled connection. See [database-safety.md](database-safety.md#mysql-and-aurora-mysql).

## Wiring

Start it where the service starts its other background consumers. Gate it behind config, and skip it locally:

```go
func StartLifecycleConsumer(ctx context.Context, store Store) error {
	if !cfg.EnableLifecycleConsumer { // e.g. ENABLE_LIFECYCLE_CONSUMER
		logger.Info("lifecycle: consumer disabled")
		return nil
	}
	gesUser := cfg.GESKafkaUser // the user declared in workiva.yml
	sender, err := ges.NewProducer(ges.NewGESConfig(gesUser))
	if err != nil {
		return fmt.Errorf("lifecycle: create GES producer: %w", err)
	}
	handler := NewHandler(store, producer.NewProducer(sender))

	c, err := consumer.NewLifecycleConsumer(gesUser, "my-service", handler) // stable group ID
	if err != nil {
		return fmt.Errorf("lifecycle: create consumer: %w", err)
	}
	c.StartConsumers(ctx) // non-blocking; stops when ctx is cancelled
	return nil
}
```

Pass a context that's cancelled on shutdown, and close the producer (`sender.Close()`) after consumption stops.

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
        my-service-ges-go-user:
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
                  name: "group."
                  patternType: prefix
                  type: group
```

Add the enable flag to each environment's config, matching the repo's convention. Leave it off locally.

## Tests

Mock `Publisher` (a fake that records events is enough) and `Store`. Assert on the recorded events:

```go
func TestDeleteWorkspace_PublishesFailedOnError(t *testing.T) {
	pub := &fakePublisher{}
	h := NewHandler(&fakeStore{deleteErr: errors.New("boom")}, pub)

	ok, err := h.DeleteWorkspace(ctx, workspaceEvent("org1", "ws1", false))

	require.False(t, ok)
	require.Error(t, err)
	require.Len(t, pub.events, 1)
	require.Equal(t, common.WorkivaOperationContext_WORKIVA_OPERATION_FAILED, pub.events[0].GetContext().GetState())
	require.Equal(t, "boom", pub.events[0].GetData().GetErrors()[0].GetMessage())
}
```

Build test events with `&lifecycle.LifecycleDomainEvent{Context: &common.WorkivaEventContext{Type: consumer.WorkspaceDeleteEventType, OrganizationId: ..., WorkspaceId: ..., CorrelationId: ...}, Data: &lifecycle.Lifecycle{DryRun: dry}}`.

Cover: success, failure, dry run (assert the store's delete wasn't called), the no-data level, and a repeat delete returning 0. The library also ships `consumer/handler_mock.go` and `producer/mock.go` if the repo uses testify mocks.
