---
name: customer-data-deletion
description: Adds Workiva customer data deletion (workspace deletion) to a service by wiring it into the Platform Lifecycle flow - consume `workiva.lifecycle.v1.lifecycle-domain-event`, delete or dry-run count the workspace's data, and publish a `LifecycleOperationEvent` result - using the Go `Workiva/lifecycle` library, the JVM `platform-lifecycle` library (Java and Kotlin), the Python `w-platform-lifecycle` library, or the TypeScript `@workiva/platform-lifecycle` library, then open a PR with manual testing steps. Use whenever a repo stores customer data and needs to comply with the Customer Data Deletion policy, or the user mentions workspace deletion, data deletion, tenant offboarding, shred, data retention, lifecycle domain events, LifecycleEventHandler, consumer.Handler, or reviewing an existing deletion implementation - even if they don't name the library.
metadata:
  owner: macleodbroad-wf
  version: "1.6.0"
---

# Customer Data Deletion

When a customer leaves Workiva, a deletion event is published for each of its workspaces. Every service that stores customer data must delete that workspace's data within 180 days and report back. The policy (see [references/policy.md](references/policy.md)) requires each service to:

- **Listen to** `workiva.lifecycle.v1.lifecycle-domain-event`.
- **Act on** it: delete the workspace's data, or count it without deleting when `dryRun` is set.
- **Respond to** it: publish a `LifecycleOperationEvent` to `workiva.lifecycle.v1.lifecycle-operation-event` saying what happened.

Platform ships a library per stack that handles the consuming, the safety check against identity-services, and the event plumbing. Your job is mostly the part only the service knows: *what data belongs to this workspace, and how do we delete or count it*.

**Scope: workspace deletion only.** Organization deletion runs only after every workspace in the org has been deleted, doesn't iterate workspaces, and has no participating services yet. Don't implement it: the organization handler methods log the event and return without deleting or publishing (step 4). List any org-scoped data you find as a follow-up.

## Workflow

### 1. Map the data before writing code

Find every datastore the service owns (tables, buckets, indexes, caches, queues, files, and data held for it by other services) and record, for each one, the key that ties a row or object to a tenant: workspace ID, organization ID, or something that resolves to one of them. Look at schema and migration files, repository/DAO layers, `workiva.yml` resources, and helm values.

- **Workspace-scoped data** is what the workspace handlers delete.
- **Org-scoped data** is out of scope. Record it for the PR's follow-ups.

Prefer deletion logic the service already has (a "shred", "erase", "purge", support/admin "delete by workspace" action, or a crisis-response path) over writing new queries. Wiring an existing, tested path into the lifecycle flow is usually the right change.

If some data's tenancy can't be determined from the code, say so in your summary rather than guessing. Knowing the tenancy of all stored data is itself a policy requirement.

### 2. Pick the library for the stack

| Stack | Library | Reference |
|---|---|---|
| Go | `github.com/Workiva/lifecycle` (`lifecycle/consumer`, `lifecycle/producer`, `lifecycle/events`) | [references/go.md](references/go.md) |
| Java or Kotlin | `com.workiva.platform:platform-lifecycle` | [references/jvm.md](references/jvm.md) |
| Python | `w-platform-lifecycle` (`workiva_platform_lifecycle`) | [references/python.md](references/python.md) |
| TypeScript (Node.js) | `@workiva/platform-lifecycle` | [references/typescript.md](references/typescript.md) |

Read the matching reference now. It has the exact interfaces, wiring, and `workiva.yml` snippets.

Use the library, including from Kotlin and Spring services. Don't hand-roll a `@KafkaListener`, a raw GES consumer, or a `kafkajs`/`confluent-kafka` consumer. The library runs the identity-services safety check (the workspace must be inactive with no members) before any non-dry-run handler is called. A hand-rolled consumer silently drops that safety check, and its event topics and contexts drift from the standard.

The library READMEs are out of date in ways that break builds. Trust the library source over them:
- Use topic names `workiva.lifecycle.v1.*`, not `workiva.alpha.lifecycle.v0.*`.
- Java handler methods return `void`, not `LifecycleOperationEvent`.
- The Go completion state is `WORKIVA_OPERATION_COMPLETE`. `WORKIVA_OPERATION_COMPLETED` doesn't exist.

### 3. Add the dependency

Add the library at the latest version compatible with the repo's toolchain. Newer releases can require a newer Go version or other major dependency upgrades; pick the newest one that builds without upgrading unrelated dependencies, and note the gap in the PR. For Go, check `go list -m -versions github.com/Workiva/lifecycle`. For the JVM, use the repo's existing platform SDK version property if it has one. Also confirm the repo already has (or add) the GES client and `events-idl` generated types that the library depends on.

### 4. Implement the handler

The library's handler interface has four methods. Implement the two workspace ones (delete and dry run) fully. Make the two organization ones log the event (org ID, correlation ID, "not implemented") and return without deleting anything or publishing an operation event.

For the workspace methods:

- **Always publish exactly one terminal operation event:** COMPLETE on success, FAILED on error. The consumer commits the Kafka offset whether or not the handler errors, and the event is not redelivered. A published FAILED event is the only way the lifecycle orchestrator learns something went wrong, and silence looks like a hung deletion. Publish FAILED even for validation-style failures inside the handler.
- **Give FAILED a fixed reason, not raw exception text.** Driver and SQL errors can carry statements and literal values, and the operation event is shown in Support Viewer. Publish a fixed message plus the exception class or error code, and keep the full error in the service's logs.
- **Respond even when the workspace has no data:** publish COMPLETE with 0 entities affected.
- **Make dry runs count without deleting.** Run the same selection the delete would run and report the count. No writes, no side effects on other services.
- **Report `entitiesAffected`** with the number of rows or objects deleted (or that would be deleted). Use details for per-type counts when there's more than one kind of entity.
- **Make deletes idempotent.** Duplicate events are expected, and the orchestrator may resend after a FAILED. Deleting already-deleted data should succeed with a count of 0, not error.
- **Never delete Workiva-owned or shared data.** If the service keeps platform-wide data under a Workiva org or a shared/default workspace (fonts, templates, seed content), guard against deleting it explicitly and publish FAILED with a reason if asked to.
- **Run the delete where step 4a says** (a recurring job when the service has a job system). Publish an in-progress state (`QUEUED`, then `STARTED`) when the work isn't done in the handler, and build the final COMPLETE or FAILED event from the original domain event so the operation ID matches.
- **Log receipt and outcome** with organization ID, workspace ID, event type, dry-run flag, correlation ID, and entity count. Support uses these logs to answer "did service X delete workspace Y?"
- **Use the event's identity when calling other services.** Downstream calls made while deleting need a background or service context built from the event (correlation ID, performer). There's no user request context.

Keep the handler thin. Put the delete and count logic in the service's domain or repository layer, next to the existing data access code, so it gets tested like the rest of it.

Keep code comments to the safety constraints a maintainer could break without knowing: why a transaction runs at READ COMMITTED (and needs ROW or MIXED binlog), a scan that must run once per request on the replica because its column has no index, why rows are detached or deleted in a given order, why rows other workspaces reference are kept, a key derived from how another code path writes it, and the no-concurrent-writes assumption. Match the repo's comment density. Don't write KDoc or docstrings that restate a name, comments that narrate the next lines, or notes about what changed; the design explanation belongs in the PR description.

### 4a. Keep the database safe

A workspace can hold millions of rows, and deletion events arrive in bursts (an org offboarding, a resend after an outage). Deletion code that's fine in a test database can stall production for every tenant. Read [references/database-safety.md](references/database-safety.md) before writing any delete or count query: it has the recurring-job pattern, the inactive-workspace optimizations, and the gotchas for MySQL/Aurora, PostgreSQL, SQL Server, DynamoDB/S3, ORMs, and each Kafka library. Then hold every delete and count query to these rules:

- **Run deletion in a recurring job when the service has a job system** (JobRunr, `@Scheduled` with ShedLock, a scheduled executor, a work-queue table). The handler records a request row and publishes QUEUED; a cluster-wide singleton job does one bounded slice per run (defaults: every 5 minutes, off-peak 00:00-06:00 local, at most 60 seconds or 10,000 rows), persists progress, and publishes STARTED, then COMPLETE or FAILED. Without a job system, use a single worker with a cross-pod lock and a time budget.
- **Re-run the safety check before every deletion run.** The library checks that the workspace is inactive with no members once, when the event arrives, but a recurring job can delete for weeks, and a workspace can be reactivated or regain members in that time. At the start of each run, and before resuming after a pause or a restart, ask identity-services again for each non-dry-run request, using the library's validator or identity client (the language reference has the call). If it refuses, delete nothing more and publish FAILED with a fixed reason and what was deleted so far. If identity-services errors or can't be reached, skip the run without deleting; it counts as a run without progress. Never delete when the check can't be completed.
- **Assume nothing writes to the workspace while it's deleted.** While the safety check holds, no user can add or change the workspace's data. Find keys on the read replica with non-locking reads, walk each table once in primary-key order with a persisted cursor, and delete on the primary by primary key. Don't add row-level re-walks, re-checks or locks against concurrent writers; the per-run safety check above is the only re-check deletion needs. If something does write, the foreign key rejects that batch, it rolls back, and the no-progress rule publishes FAILED. Still check for background jobs in this service that write without a user, and keep guards for rows other workspaces reference. State the assumption in the PR.
- **Keep session settings on a dedicated purge connection.** Any session-level setting a purge changes (MySQL `foreign_key_checks`, a trigger-guard variable such as `@purge_in_progress`, the isolation level, lock and statement timeouts) goes on a connection held for the purge, such as Go's `db.Conn(ctx)` or a JDBC connection taken out for the run, never on a pool handle. In a `finally`, reset every setting, or close the connection instead of returning it to the pool. Prefer per-transaction forms (`SET TRANSACTION ISOLATION LEVEL READ COMMITTED`, Postgres `SET LOCAL`). Pools don't reset SQL session variables, so a leaked setting turns off foreign keys or audit triggers for other tenants' writes.
- **Avoid new indexes.** A scanning `DELETE` under MySQL's REPEATABLE READ locks every row it scans, across tenants, so every delete-path lookup must use an index, verified in the migrations. Get there without a new one:
  - Find rows by the workspace's ownership key in one walk (for example every row `created_by` one of the workspace's saved users) instead of walking from each parent to its related rows. Subtypes stored in the same table (reviews, copies, drafts) come back from the same walk.
  - Question lookups copied from interactive code. Code that deletes one entity has to find that entity's children; deleting a whole workspace often reaches the same rows through the ownership walk. Delete order only matters where a real foreign key enforces it, so check the schema rather than copying the interactive path's order.
  - Otherwise use the parent's indexed foreign key, a primary key derived from the parent, or one scan per request saved in the request's progress.
  - Otherwise walk the whole table by primary key once per deletion: plain non-locking reads (on the replica when there is one), each statement bounded to a page of primary keys, filtered on the owner column, paced like the deletes, with the cursor saved in the request's progress. It's slower than an index but costs nothing outside deletion.
  - Add an index only when the walk can't finish: there's no persisted cursor and one walk of the table doesn't fit the deletion's time budget. Add it online, make the consumer refuse to start until it exists, and list it in the PR as a pre-enablement step. Confirm a data assumption (for example "every child row belongs to its parent's workspace") with a one-off query on the replica, off-peak, listed under "Before enabling", rather than with an index.
- **Delete in batches of 500-1,000 rows, each its own short transaction,** bounded by rows rather than parent entities, at READ COMMITTED where the binlog format allows. Write bulk `DELETE` statements, children first; ORM per-entity deletes and interactive shred code delete one row at a time.
- **Pace and cap the work:** sleep between batches at least as long as the batch took, run one workspace deletion per service at a time (one per workspace), and set statement and lock timeouts so a stuck batch fails fast. Concurrency stays fixed as pods scale.
- **Keep the Kafka handler fast:** slow work off the poll thread, new consumer groups starting at the latest offset.
- **Count on a read replica, only for dry runs,** capped and marked approximate; a real delete sums the rows each batch deleted. Add indexes for the delete path only, never just to make a count cheap.
- **Retry the failing batch with real backoff;** a whole-delete retry repeats all the load.

### 5. Wire the consumer into startup

- Create the GES producer and the library consumer once at service startup, using the service's GES Kafka user.
- Use a **stable consumer group ID** (such as the service name) so each event is handled by one pod, not every pod.
- Gate startup behind the service's existing config or feature-flag mechanism (for example `ENABLE_LIFECYCLE_CONSUMER`), and skip it in local and test environments where there's no Kafka or identity-services. Default it off in deployed environments until the Kafka ACLs and service token are confirmed, and list per-environment enablement in the PR's deploy steps.
- Close the consumer on shutdown if the service has a shutdown hook and the library version supports it.

Follow how the service already starts its other background workers or GES consumers. Don't invent a new bootstrap pattern.

### 6. Declare infrastructure in `workiva.yml` (and helm, if the repo templates Kafka there)

The service needs:
- `kafka.global` entries: `workiva.lifecycle.v1.lifecycle-domain-event: Read` and `workiva.lifecycle.v1.lifecycle-operation-event: Write`.
- A Kafka user with TLS auth and ACLs for Read on the domain-event topic, Write on the operation-event topic, and Read on the consumer group so the stable group can commit offsets. The JVM GES client prefixes group IDs with `group.`, so a `group.` prefix ACL covers it; the Python and TypeScript libraries use the group ID as given, so grant that exact ID. Follow the language reference.
- An IAM service token (`serviceToken: enabled: true`), so the library's safety check can call identity-services.
- `kafka.outbox: <RDS resource>` only if you use the outbox producer.

If the service already has a GES user, add the ACLs to it rather than creating a second user. Snippets are in the language reference.

### 7. Test

At minimum, unit-test the handler with the producer mocked. Assert on the published event, not only on the return value:
- Delete succeeds: COMPLETE is published with the right `entitiesAffected`, and the data is gone.
- Delete fails: FAILED is published with the error message, and the handler returns or logs the error.
- Dry run: COMPLETE is published with the count, and nothing is deleted.
- Workspace with no data: COMPLETE with 0 entities.
- A duplicate event after a successful delete: succeeds with 0 entities.
- A later run where the safety check now refuses: FAILED is published and nothing more is deleted. A run where identity-services errors: nothing is deleted and nothing is published.
- Organization events: nothing is deleted and nothing is published.
- The Workiva or shared-data guard, if applicable.

Add repository-level tests for the new delete and count queries, using the same harness the repo already uses for its data layer.

### 8. Open the PR

Commit the change on a branch and open a PR (don't change commit authorship). The PR description must include these sections:

- **Summary:** what is deleted and counted, which datastores are covered, and how the consumer is enabled.
- **Not covered / follow-ups:** org-scoped data (organization deletion isn't implemented), data whose tenancy you couldn't determine, workspace data that reused deletion code deliberately skips, and anything else excluded.
- **Changes to shared code:** if you changed existing deletion code that other paths also use (a support action, crisis API, or admin tool), say what changed and why, so reviewers can check those paths too.
- **Database safety:** how deletion is throttled (recurring job, budgets, off-peak window, concurrency cap), the no-concurrent-writes assumption, each lookup's access path and any new index it needs, and a "Before enabling" list from the last section of [references/database-safety.md](references/database-safety.md).
- **Deploy steps:** enabling the consumer flag per environment, confirming the Kafka ACLs and service token were provisioned, registering expected completion events with support-viewer-service if the team uses it, and adding support tooling for deletion status or dry runs if the service doesn't have it.
- **Manual testing:** link [Data Deletion @ Workiva](https://sandbox.wdesk.com/a/QWNjb3VudB82NzE5NTMwMjcyOTQ4MjI0/doc/bae22f154ef54d3a9e2cd79f42877d72) and include the steps below, with the service's name and the tables or objects to check filled in.

Manual testing template:

```markdown
## Manual testing

Follow [Data Deletion @ Workiva](https://sandbox.wdesk.com/a/QWNjb3VudB82NzE5NTMwMjcyOTQ4MjI0/doc/bae22f154ef54d3a9e2cd79f42877d72) in a non-production environment with the consumer enabled:

1. Create a test workspace and add data to <service> in it (<what to create>).
2. Remove all users from the workspace and set it to Archived (Inactive).
3. In Support Viewer, open the Support Viewer Service **Actions** page and select **Submit Delete Workspace or Organization Lifecycle Event to GES**.
4. Enter the workspace and org IDs, set TargetType to **Workspace**, DryRun to **True**, check **Destructive Operation, Confirmation Required**, and click **Perform Action**.
5. On the **Data Viewer** page, select **Lifecycle Domain Events Produced**, filter by the workspace ID, and open the correlation ID. Confirm a COMPLETE event from <service> with Affected equal to <expected count>, and that no data was deleted (<how to check>).
6. Repeat steps 4–5 with DryRun set to **False** (requires secondary SSE approval). Confirm a COMPLETE event from <service> and that the workspace's data is gone (<how to check>), while data in other workspaces is untouched.
7. Re-submit the same deletion and confirm COMPLETE with Affected 0.
8. Check the <service> logs for the correlation ID to confirm receipt and outcome were logged.
```

Close with a short summary that links the PR and repeats the follow-ups.

## Checklist before you finish

- [ ] Every datastore holding customer data is mapped to a tenancy level; workspace-scoped data is covered by the workspace handlers, and org-scoped data is listed as a follow-up.
- [ ] Both workspace handler methods publish a terminal operation event on every code path, including errors and empty workspaces.
- [ ] Organization handler methods log and return without deleting or publishing.
- [ ] Dry runs never write.
- [ ] Every delete-path lookup uses an existing index (verified in the migrations) or a bounded primary-key walk with a saved cursor: one walk by the workspace's ownership key, no lookups copied from interactive code that the walk already covers. A new index exists only where a walk can't finish, is added online, and is called out as a pre-enablement step. Counts and one-off checks never get their own index.
- [ ] Every deletion run re-checks the safety check for non-dry-run requests before deleting: a refusal publishes FAILED, an identity-services error skips the run, and a test covers both.
- [ ] The deletion assumes no concurrent writes (no row-level re-walks, re-checks or locks against writers), and the PR states that assumption.
- [ ] Session-level settings (foreign key checks, trigger guards, isolation level, timeouts) live on a dedicated purge connection that is reset or closed afterwards, never on a pooled handle.
- [ ] FAILED events carry a fixed reason and error class, not raw exception text.
- [ ] Code comments cover only safety constraints; no comments restating names or narrating code.
- [ ] Deletes run in a recurring job (or a single capped worker) in bounded, paced, separately committed batches; keys come from the replica and rows are deleted by primary key; dry-run counts run on the replica; the consumer starts at the latest offset.
- [ ] The PR has a `Database safety` section with a "Before enabling" list.
- [ ] Deletes are idempotent and can't touch Workiva-owned or shared data.
- [ ] `v1` topics, a stable group ID, Kafka ACLs (including the consumer group, in the form the language reference gives), and a service token are in `workiva.yml` or helm.
- [ ] The consumer starts at boot behind a flag, and is off in local and tests.
- [ ] Handler tests assert on the published events.
- [ ] Build and tests pass.
- [ ] The PR description has the manual testing section linking Data Deletion @ Workiva.
