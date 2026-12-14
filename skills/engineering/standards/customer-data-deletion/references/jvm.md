# Java and Kotlin: `platform-lifecycle`

Source: [platform-sdk-java/platform-lifecycle](https://github.com/Workiva/platform-sdk-java/tree/master/platform-lifecycle). The module README is stale. It shows handler methods returning `LifecycleOperationEvent` and `workiva.alpha.lifecycle.v0.*` topics. The real interface returns `void`, and the topic is `workiva.lifecycle.v1.lifecycle-domain-event`. Trust the source.

Kotlin services use this same library. Implement `LifecycleEventHandler` in Kotlin and start a `DefaultConsumer`. Don't write a Spring `@KafkaListener` for the lifecycle topic: you'd lose the library's identity-services safety check and its standard operation-event context.

## Contents
- [Dependency](#dependency)
- [What the library does for you](#what-the-library-does-for-you)
- [Handler (Java)](#handler-java)
- [Handler (Kotlin)](#handler-kotlin)
- [Long-running deletes](#long-running-deletes)
- [Wiring](#wiring)
- [workiva.yml](#workivayml)
- [Tests](#tests)

## Dependency

Use the platform SDK version the repo already pins for other `com.workiva.platform` artifacts.

Gradle (Groovy or a version catalog):
```groovy
implementation "com.workiva.platform:platform-lifecycle:${versions.platform}"
```
```toml
# gradle/libs.versions.toml
platform-lifecycle = { module = "com.workiva.platform:platform-lifecycle", version.ref = "platform" }
```

Maven:
```xml
<dependency>
  <groupId>com.workiva.platform</groupId>
  <artifactId>platform-lifecycle</artifactId>
  <version>${platform-version}</version>
</dependency>
```

If the repo uses Gradle lockfiles, regenerate them (`./gradlew dependencies --write-locks` or the repo's equivalent).

## What the library does for you

Package `com.workiva.platform.lifecycle`:

- **`LifecycleEventHandler`**: you implement this.
  ```java
  void deleteWorkspaceDryRun(LifecycleDomainEvent event);
  void deleteWorkspace(LifecycleDomainEvent event);
  void deleteOrganizationDryRun(LifecycleDomainEvent event);
  void deleteOrganization(LifecycleDomainEvent event);
  ```
- **`DefaultConsumer(handler, clientId)`**:
  - Subscribes to `Topic.DOMAIN_EVENT`.
  - Runs `DefaultEventValidator`: the type must be supported and the org ID (and workspace ID, for workspace events) set; for non-dry runs, identity-services must report the target inactive with no members. Invalid events are logged and dropped.
  - Dispatches to the four handler methods. Exceptions thrown by the handler are rethrown to the GES consumer and are not turned into a FAILED event for you.
  - Start it with `consume(DefaultConsumer.configBuilder().withUser(gesUser).withConsumerGroup(groupId).build())`. Do **not** call `consumeLifecycleTopic()` or `consumeLifecycleTopicWithGroupId(groupId)` (or omit `.withUser(gesUser)` on `configBuilder()`): those connect as GES's default `ges-public-user`, which won't have the service's TLS secrets (`/run/secrets/kafka/ges/<user>/`) or lifecycle topic/group ACLs.
  - From platform SDK 3.4.78, the class is `AutoCloseable`; `close()` it on shutdown. Earlier versions have no `close()`, so the consumer stops with the JVM. If the repo is on an older 3.4.x, bump its platform version to at least 3.4.78 and close the consumer. Only if the bump breaks the build (or the repo is on an older major line such as 3.0.x), keep the current version, drop the close wiring below, and list the upgrade as a follow-up in the PR.
  - `clientId` is the service's IAM OAuth2 client ID, used for the identity-services calls.
- **`DefaultProducer(gesUser)`** implements `LifecycleOperationEventProducer`:
  - `sendLifecycleMessage(event)` is synchronous and throws `Exception`.
  - `sendLifecycleMessageAsync(event)` returns a `Future`.
- **`DefaultOutboxProducer(gesUser)`**: same as `DefaultProducer`, but writes through the transactional outbox. Use it only if the service already uses a GES outbox (`kafka.outbox` in `workiva.yml`). It lets you commit the delete and the event together.
- **`LifecycleOperationEventBuilder(domainEvent)`**:
  - Copies the org, workspace, performer, correlation ID (as the operation ID) and dry-run flag.
  - State methods: `stateComplete()` (also sets progress to 100), `stateFailed()`, `stateStarted()`, `stateAcknowledged()`, `stateCancelled()`.
  - `withAffected(int)`
  - `withDetails(Map<String, WorkivaEventContext.Attribute>)`
  - `withErrors(com.workiva.lifecycle.v1.Error...)`
  - `build()`
- **`EventTypes.WORKSPACE_DELETE` / `EventTypes.ORGANIZATION_DELETE`**: the event type strings.

## Handler (Java)

```java
@Slf4j
public class MyLifecycleEventHandler implements LifecycleEventHandler {
  private final MyDataStore store;                     // existing data layer
  private final LifecycleOperationEventProducer producer;

  public MyLifecycleEventHandler(MyDataStore store, LifecycleOperationEventProducer producer) {
    this.store = store;
    this.producer = producer;
  }

  @Override
  public void deleteWorkspace(LifecycleDomainEvent event) {
    run(event, "deleteWorkspace", () -> store.deleteByWorkspace(event.getContext().getWorkspaceId()));
  }

  @Override
  public void deleteWorkspaceDryRun(LifecycleDomainEvent event) {
    run(event, "deleteWorkspaceDryRun", () -> store.countByWorkspace(event.getContext().getWorkspaceId()));
  }

  // Organization deletion is out of scope for now: it runs only after every
  // workspace in the org has been deleted, and no service participates in it yet.
  @Override
  public void deleteOrganization(LifecycleDomainEvent event) {
    orgNotHandled(event, "deleteOrganization");
  }

  @Override
  public void deleteOrganizationDryRun(LifecycleDomainEvent event) {
    orgNotHandled(event, "deleteOrganizationDryRun");
  }

  private void orgNotHandled(LifecycleDomainEvent event, String op) {
    log.info("lifecycle {} not implemented; ignoring org={} correlationId={}",
        op, event.getContext().getOrganizationId(), event.getContext().getCorrelationId());
  }

  private void run(LifecycleDomainEvent event, String op, Callable<Integer> work) {
    var ctx = event.getContext();
    log.info("lifecycle {} received org={} workspace={} correlationId={}",
        op, ctx.getOrganizationId(), ctx.getWorkspaceId(), ctx.getCorrelationId());
    try {
      int affected = work.call();
      log.info("lifecycle {} completed affected={}", op, affected);
      send(new LifecycleOperationEventBuilder(event).stateComplete().withAffected(affected));
    } catch (Exception e) {
      log.error("lifecycle {} failed", op, e);
      var b = new LifecycleOperationEventBuilder(event).stateFailed();
      if (e.getMessage() != null) {
        b.withErrors(com.workiva.lifecycle.v1.Error.newBuilder().setMessage(e.getMessage()).build());
      }
      send(b);
    }
  }

  private void send(LifecycleOperationEventBuilder builder) {
    try {
      producer.sendLifecycleMessage(builder.build());
    } catch (Exception e) {
      log.error("lifecycle failed to publish operation event", e);
    }
  }
}
```

For per-type counts, add `withDetails(Map.of("documents", attr(n1), "comments", attr(n2)))`, where `attr` builds a `WorkivaEventContext.Attribute` with `setContent(String.valueOf(n))`.

## Handler (Kotlin)

```kotlin
class MyLifecycleEventHandler(
    private val store: MyDataStore,
    private val producer: LifecycleOperationEventProducer,
) : LifecycleEventHandler {
    private val log = LoggerFactory.getLogger(javaClass)

    override fun deleteWorkspace(event: LifecycleDomainEvent) =
        run(event, "deleteWorkspace") { store.deleteByWorkspace(event.context.organizationId, event.context.workspaceId) }

    override fun deleteWorkspaceDryRun(event: LifecycleDomainEvent) =
        run(event, "deleteWorkspaceDryRun") { store.countByWorkspace(event.context.organizationId, event.context.workspaceId) }

    // Organization deletion is out of scope for now; see the Java handler.
    override fun deleteOrganization(event: LifecycleDomainEvent) = orgNotHandled(event, "deleteOrganization")

    override fun deleteOrganizationDryRun(event: LifecycleDomainEvent) = orgNotHandled(event, "deleteOrganizationDryRun")

    private fun orgNotHandled(event: LifecycleDomainEvent, op: String) {
        log.info("lifecycle {} not implemented; ignoring org={} correlationId={}",
            op, event.context.organizationId, event.context.correlationId)
    }

    private fun run(event: LifecycleDomainEvent, op: String, work: () -> Int) {
        log.info("lifecycle {} received org={} workspace={}", op, event.context.organizationId, event.context.workspaceId)
        val result = try {
            val affected = work()
            LifecycleOperationEventBuilder(event).stateComplete().withAffected(affected)
        } catch (e: Exception) {
            log.error("lifecycle {} failed", op, e)
            LifecycleOperationEventBuilder(event).stateFailed()
                .withErrors(Error.newBuilder().setMessage(e.message ?: e.javaClass.name).build())
        }
        try {
            producer.sendLifecycleMessage(result.build())
        } catch (e: Exception) {
            log.error("lifecycle failed to publish operation event", e)
        }
    }
}
```

If the service enqueues work (for example, a job per workspace), publish `stateStarted()` from the handler and the terminal event from the job. Build that event from the original `LifecycleDomainEvent` so the operation ID matches. Don't throw and rely on redelivery.

## Long-running deletes

When the service has a job system, deletion runs in the recurring job described in [database-safety.md](database-safety.md#the-recurring-deletion-job); this is the JVM side of it:

1. In the handler, record the request with the serialized event (`event.toByteArray()`), publish an acknowledgement (`stateAcknowledged()`; the JVM builder has no queued state), and return. If recording fails, publish FAILED.
2. At the start of each run, for a non-dry-run request, re-run the safety check on the stored event: `new DefaultEventValidator(clientId).validate(event)` (inject an `EventValidator` so tests can stub it). If it throws, skip the run without deleting; it counts as a run without progress. If it returns `false`, publish FAILED with a fixed reason ("workspace is no longer inactive or has members") and what was deleted so far, and finish the request.
3. Do one bounded slice of the delete or count. When it's finished, build COMPLETE (total count) or FAILED from the stored event so the operation ID matches.
4. Make the job idempotent: retries and duplicate events must be safe.

`DefaultConsumer` logs and drops events its validator refuses, so the orchestrator gets no answer. Wrap `DefaultEventValidator` in a delegating `EventValidator` that publishes FAILED with a fixed reason when the delegate returns `false` or throws, and pass it to the consumer with `new DefaultConsumer(handler, validator)`.

Purge session settings (`foreign_key_checks`, trigger guards, isolation, timeouts) go on one JDBC connection taken out for the run and reset in a `finally` before it's closed, never on the pooled `DataSource`; HikariCP doesn't reset SQL session variables. See [database-safety.md](database-safety.md#mysql-and-aurora-mysql).

## Wiring

### Spring (Java or Kotlin)

```kotlin
@Configuration
@ConditionalOnProperty("lifecycle.enabled", havingValue = "true") // off locally and in tests
class LifecycleConfiguration {
    @Bean
    fun lifecycleProducer(@Value("\${ges.kafka-user}") gesUser: String): LifecycleOperationEventProducer =
        DefaultProducer(gesUser)

    @Bean
    fun lifecycleEventHandler(store: MyDataStore, producer: LifecycleOperationEventProducer) =
        MyLifecycleEventHandler(store, producer)

    @Bean
    fun lifecycleEventValidator(@Value("\${iam.client-id}") clientId: String): EventValidator =
        DefaultEventValidator(clientId)

    @Bean(destroyMethod = "close")
    fun lifecycleConsumer(
        handler: LifecycleEventHandler,
        validator: EventValidator,
        @Value("\${ges.kafka-user}") gesUser: String,
    ): DefaultConsumer = DefaultConsumer(handler, validator).also {
        it.consume(
            DefaultConsumer.configBuilder()
                .withUser(gesUser)
                .withConsumerGroup("my-service")
                .build()
        )
    }
}
```

If the repo splits providers into Gradle modules (for example `mod-provider/wk-ges`), add a matching module for lifecycle and include it in `settings.gradle` and the app's dependencies. Reuse the repo's existing Spring profile or condition style for gating.

### Guice, Dagger, or plain Java

Provide the producer and handler from the service's existing DI module (Guice `@Provides` or Dagger `@Provides` in the same module that wires its other GES clients), then start the consumer where the service starts its other background workers:

```java
@Provides @Singleton
LifecycleOperationEventProducer lifecycleProducer(RuntimeOptions opts) {
  return new DefaultProducer(opts.getGesKafkaUser());
}

// at startup, behind the service's enable flag:
DefaultConsumer consumer = new DefaultConsumer(handler, opts.getIamClientId());
consumer.consume(
    DefaultConsumer.configBuilder()
        .withUser(opts.getGesKafkaUser())
        .withConsumerGroup("my-service")
        .build());
Runtime.getRuntime().addShutdownHook(new Thread(consumer::close));
```

The `close()` calls above need platform SDK 3.4.78 or later. On older versions, `consumeLifecycleTopic*` may also block; if startup hangs, run it on a dedicated thread.

## workiva.yml

Add these under the service entry. If the service already has a GES user, append the ACLs to it. If Kafka users are templated in helm (`values.yaml`), make the same change there.

```yaml
    serviceToken:
      enabled: true          # DefaultEventValidator calls identity-services with an IAM service token
      oauth2Clients:
        - clientId: "my-service"
    kafka:
      global:
        workiva.lifecycle.v1.lifecycle-domain-event: Read
        workiva.lifecycle.v1.lifecycle-operation-event: Write
      # outbox: MyServiceRds   # only with DefaultOutboxProducer
      users:
        my-service-ges-java-user:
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

## Tests

Mock `LifecycleOperationEventProducer` and capture the event:

```java
@Test
void deleteWorkspace_publishesFailedWhenStoreThrows() throws Exception {
  when(store.deleteByWorkspace("ws1")).thenThrow(new RuntimeException("boom"));
  handler.deleteWorkspace(event(EventTypes.WORKSPACE_DELETE, "org1", "ws1", false));

  var captor = ArgumentCaptor.forClass(LifecycleOperationEvent.class);
  verify(producer).sendLifecycleMessage(captor.capture());
  assertEquals(WorkivaOperationContext.State.WORKIVA_OPERATION_FAILED, captor.getValue().getContext().getState());
  assertEquals("boom", captor.getValue().getData().getErrors(0).getMessage());
}
```

Build test events with `LifecycleDomainEvent.newBuilder().setContext(WorkivaEventContext.newBuilder().setType(...).setOrganizationId(...).setWorkspaceId(...).setCorrelationId(...)).setData(Lifecycle.newBuilder().setDryRun(dry))`.

Cover: success, failure, dry run (verify the store's delete was never called), the no-data level (COMPLETE with 0), and a repeat delete.
