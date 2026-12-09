# Database safety for workspace deletion

Lessons from reviewing and fixing 20 workspace-deletion PRs across Go, JVM, Python and TypeScript services. Read the section for each datastore and framework the service uses. The rules in SKILL.md step 4a apply everywhere; this file has the patterns and the engine-specific gotchas behind them.

## Contents
- [The recurring deletion job](#the-recurring-deletion-job)
- [Inactive-workspace optimizations](#inactive-workspace-optimizations)
- [Services without a job system](#services-without-a-job-system)
- [MySQL and Aurora MySQL](#mysql-and-aurora-mysql)
- [PostgreSQL](#postgresql)
- [SQL Server](#sql-server)
- [DynamoDB and S3](#dynamodb-and-s3)
- [ORMs and generated code](#orms-and-generated-code)
- [Kafka consumer defaults by library](#kafka-consumer-defaults-by-library)
- [Counting](#counting)
- [Before enabling](#before-enabling)

## The recurring deletion job

Use this whenever the service already has a job system (JobRunr, Spring `@Scheduled` with ShedLock, a scheduled executor, a durable work-queue table, a worker queue). It makes the database cost of deletion a fixed, configurable slice of time, however many workspaces are queued and however many pods run.

1. **The Kafka handler records the request and returns.** Validate the event, insert a row into a small request table keyed by operation ID (the domain event's correlation ID), publish QUEUED. Store: operation ID (PK), organization ID, workspace ID, dry-run flag, the serialized domain event (to build the final operation event), state (`PENDING`, `RUNNING`, `COMPLETE`, `FAILED`), run count, progress (cursor plus running per-type totals), approximate flag, last error, timestamps. Index `(state, created_at)`. A duplicate event for a PENDING or RUNNING operation is ignored; for a finished one, republish its terminal event.
2. **A recurring job runs once cluster-wide** using the service's own scheduler: a JobRunr recurring job (JobRunr runs each recurring job once across the cluster), `@Scheduled` plus ShedLock, a scheduled executor holding a MySQL `GET_LOCK` or Postgres `pg_try_advisory_lock` on a dedicated connection, or a work-queue item that reschedules itself.
3. **Each run re-checks the workspace before deleting.** The library's safety check ran once, when the event arrived, possibly weeks ago. For a non-dry-run request, ask identity-services again at the start of every run (and on the first run after a pause or kill switch) whether the workspace is inactive with no members, with the library's validator or identity client. A refusal finishes the request: publish FAILED with a fixed reason and what was deleted so far, and delete nothing more. An identity-services error skips the run without deleting and counts toward the no-progress rule. Don't fall back to deleting when the check can't complete.
4. **Each run does one bounded slice.** Defaults: every 5 minutes, only inside an off-peak window (00:00-06:00 local to the region), at most 60 seconds or 10,000 rows of delete work per run, whichever comes first. The 180-day deletion deadline leaves plenty of room for this pace. Pick the oldest PENDING or RUNNING request, publish STARTED on its first run, run the batched, paced delete until the budget is spent, persist progress after every batch (a crash loses at most one batch), and exit. The run that finishes publishes COMPLETE or FAILED from the stored domain event.
5. **Bound the life of a request without failing slow ones.** At the defaults one service deletes roughly 720,000 rows a night, so a large workspace can take days or weeks; the policy deadline is 180 days. Publish FAILED, with what was deleted so far, only after N consecutive runs with no progress (default 5: runs that error, or neither delete rows nor advance a cursor while work remains) or past a hard max age (default 150 days). Requests run oldest first, so state the throughput in the PR. Purge finished request rows after 30 days.
6. **Make it configurable:** cron or interval, per-run time and row budgets, batch size, pause, max age, max no-progress runs, the off-peak window (settable to always-on), and a kill switch that pauses the job.

The singleton job replaces deletion threads, in-consumer time budgets, long Kafka poll intervals, FAILED-on-shutdown logic, and cross-pod locks: state is durable, so a restart resumes. Keep the per-run safety check, startup checks for any new index, per-batch statement and lock timeouts, pacing inside a run, and capped dry-run counts.

## Inactive-workspace optimizations

The safety check confirms the workspace is inactive with no members when the event arrives, and the recurring job confirms it again before every run, so no user can write to it while it's deleted. Assume its rows don't change during that time. That removes the need for most of the protection deletes usually carry against concurrent writers. It doesn't remove the per-run safety check: that check is what stops the job deleting a workspace that was reactivated.

Do these by default:

1. **Find keys on the read replica; delete by primary key on the primary.** Key discovery (the scans and index walks that find the workspace's rows) runs on the replica, where lag doesn't matter because the set isn't growing. The primary only runs `DELETE ... WHERE <pk> IN (...)` (or a PK range) for known keys, the cheapest write there is. Without a replica, use plain non-locking reads on the primary.
2. **One ordered walk per table.** Page each table's keys once in primary-key order with a persisted cursor (last PK handled per table, saved in the request's progress). Batches never rescan, and deletes touch the clustered index sequentially. Page the keys; don't load them all at once.
3. **Drop locking defensiveness.** Key discovery needs no `SELECT ... FOR UPDATE` or locking subqueries. The delete needs no row-level re-checks for rows re-referenced mid-delete, and no re-walk of a parent's children before deleting it. Run each purge transaction at READ COMMITTED where the binlog format allows, set per transaction or on the [purge connection](#mysql-and-aurora-mysql).

If a write slips through anyway, let the database catch it: the foreign key rejects that batch, it rolls back, later runs retry it, and the no-progress rule publishes FAILED with the error. Don't add code to work around it. The foreign key only catches writes that reference rows already deleted; it doesn't stop the job deleting new rows ahead of its cursor, which is why the per-run safety check matters. Confirm per service what can still write without a user (background jobs, sync pollers, automation triggers, re-indexers, retention jobs), and keep guards for rows other workspaces can reference (shared copies, shared snapshots, shared user rows).

The same assumption shrinks the lookups. One walk over the workspace's ownership key (for example rows `created_by` its saved users) returns every row it owns, including subtypes stored in the same table, such as reviews of a binder. Lookups that navigate from each parent to its related rows usually come from interactive code that deletes one entity at a time, and are only needed for related rows the walk can't reach. Delete order only matters where a real foreign key enforces it; read the schema rather than copying the interactive path's order. In binders-service, a per-binder review lookup needed its own index. Reviews turned out to be created by the workspace's own users, and nothing references a review's binder or nodes by foreign key. One walk over `created_by` replaced it, and the PR needed no new index. A one-off query in "Before enabling" confirms the data matches.

Options, when the service needs more headroom:

4. **Pace by replica lag.** With lock contention gone, the limit is redo, binlog and replica lag; back off when lag rises instead of (or as well as) pausing in proportion to batch time.
5. **Skip per-row side effects nobody will read:** history and audit triggers (with a guard variable set only on the [purge connection](#mysql-and-aurora-mysql)), and per-row change events where downstream consumers handle their own lifecycle deletion. Keep per-key tombstones on compacted topics that need them.
6. **MySQL only: `SET SESSION foreign_key_checks = 0`** on the [purge connection](#mysql-and-aurora-mysql) only, for tables whose referencing rows all belong to the same workspace and are deleted in the same run. This removes a lookup per deleted row and can make foreign-key-check indexes unnecessary. Never use it where another workspace's rows can reference the deleted ones. SQL Server has no per-session equivalent.
7. **Drop, truncate, or expire instead of deleting rows** when the workspace's data is physically separate: per-workspace schemas, tables or partitions (dropped one at a time with pauses), or an S3 prefix owned only by the workspace (a lifecycle rule or object tags let S3 do the deleting).

## Services without a job system

Keep the delete on a single background worker (or the consumer thread, with matching poll settings) and add the same controls by hand:

- **Re-run the safety check when work starts:** a queued deletion can wait behind others, so check identity-services again when the worker picks it up and before a resent event resumes it, exactly as in the recurring job. A refusal publishes FAILED; an error means don't start.
- **Cross-pod cap of 1:** MySQL `GET_LOCK` or Postgres `pg_try_advisory_lock` held on a dedicated, unpooled connection; a Redis lease; or a job-queue mutex (JobRunr Pro `withMutex`, a rate limiter). Waiting for the lock counts against the time budget.
- **Time budget** (for example 45 minutes) that stops between batches and publishes FAILED with what was deleted; a resent event resumes because deletes are idempotent.
- **Bounded in-memory queue** that refuses new work with FAILED when full. An in-memory queue loses work on a hard kill; say so in the PR and prefer a durable table.

## MySQL and Aurora MySQL

- **The purge connection.** Session settings a purge changes (`foreign_key_checks`, trigger-guard variables like `@purge_in_progress`, `SESSION` isolation level, `innodb_lock_wait_timeout`, `max_execution_time`) apply to whichever connection runs them, and neither HikariCP nor Go's `database/sql` resets SQL session variables when a connection goes back to the pool. Go's `*sql.DB` doesn't even promise that two statements run on the same connection. Hold one connection for the purge (`db.Conn(ctx)`, a JDBC connection taken out for the run), set the toggles on it, and in a `finally` reset each one (`foreign_key_checks = 1`, `@purge_in_progress = NULL`, the default isolation level) or close the connection rather than return it. Set the isolation level per transaction where you can (`SET TRANSACTION ISOLATION LEVEL READ COMMITTED` immediately before `BEGIN`). Never run these on a pool handle: a leaked toggle turns off foreign keys or audit triggers for other tenants' writes. The same rule covers every session setting below.
- **REPEATABLE READ (the default) next-key-locks every row a statement scans,** not just the rows it deletes. A `DELETE` on an unindexed column locks the whole table and blocks every tenant's inserts until commit. Run purge sessions at READ COMMITTED to avoid gap locks; that requires `binlog_format` ROW or MIXED (under STATEMENT, MySQL rejects the delete), so check it before enabling.
- **Predicates that defeat indexes:** `OR` across two columns or two `IN (subquery)` lists (MySQL won't merge them; split into one step per indexed column), `NOT IN`/`NOT EXISTS` over large tables, `LIKE CONCAT(...)` or functions on the column (read the values first, then use a sargable `LIKE 'prefix%'`), and a primary key whose leading column you didn't filter on (add it, for example `organization_id = ?`).
- **`DELETE ... LIMIT n` restarts its scan every batch** and walks delete-marked entries that purge hasn't removed yet. Select a page of primary keys through the index (`WHERE key = ? AND id > :last ORDER BY id LIMIT n`), then delete by primary key.
- **Online DDL:** add a column with `ALGORITHM=INSTANT` and an index with `ALGORITHM=INPLACE, LOCK=NONE` in separate statements; combined, MySQL rebuilds the whole table. Set `lock_wait_timeout` to a few seconds first: a DDL waiting on a metadata lock queues all traffic behind it. Adding a STORED generated column rebuilds the table; a VIRTUAL one is metadata-only and can be indexed online.
- **Flyway records a failed migration and blocks later startups.** Make index migrations idempotent and skip (rather than fail) when the lock isn't granted, then have the consumer refuse to start until every required index exists. Repos with migrations switched off need the index applied by hand or with gh-ost.
- **Per-row triggers** (history, sequence counters) multiply every delete. Guard them with a session variable (`IF @purge_in_progress IS NULL`) set only on the purge connection and cleared before it's released, following any existing guard in the schema. Redefining a trigger is a short metadata change; give it a short `lock_wait_timeout` too.
- **`SELECT ... FOR UPDATE`** on a table without a matching index locks the whole table; check dedupe and lease queries in job tables.
- **Aurora MySQL 5.7: each `DROP TABLE` scans the buffer pool and adaptive hash index under global mutexes,** stalling the whole instance. Drop one table at a time with a pause (at least twice the drop's duration), never many schemas concurrently, and check `innodb_adaptive_hash_index` before enabling. Skip `COUNT(*)` on tables about to be dropped; it pulls them into the buffer pool. Estimate from `information_schema.TABLES.TABLE_ROWS`.
- **Java `2 ^ n` is XOR, not a power.** A backoff written that way waits milliseconds; use `1L << n` or `Math.pow`.

## PostgreSQL

- **Partitioned tables:** filter on the partition key (for example `organization_id`) or the delete locks every partition, and a new partition's creation (which needs an exclusive lock on the parent) waits behind it. Thousands of partitions can exhaust `max_locks_per_transaction`.
- **`DELETE` has no `LIMIT`:** delete through a primary-key or `ctid` subselect with `LIMIT`.
- **Long transactions hold back vacuum database-wide,** grow WAL, and stall logical-replication (Debezium) slots, then flood them at commit. SERIALIZABLE escalates predicate locks to whole tables. Use short READ COMMITTED batches.
- **Timeouts:** use `SET LOCAL statement_timeout` / `lock_timeout` inside each transaction; a plain `SET` leaks onto the pooled connection.
- **`CREATE INDEX CONCURRENTLY`** must run outside a transaction; turn off Flyway's transactional lock for that migration, or it waits forever on Flyway's own transaction.
- **`ON DELETE CASCADE` and TOAST:** one parent can cascade to millions of child rows and large blobs. Bound by rows: delete the big children in their own batches first, then the parents.

## SQL Server

- **Lock escalation:** past about 5,000 locks in one statement, SQL Server takes a table lock. Batches of 1,000 stay well under it. Set `SET LOCK_TIMEOUT` and retry the batch on lock timeout or deadlock.
- **Parameter types:** a driver that sends strings as `NVARCHAR` (Prisma does) can't seek a `VARCHAR` index; cast or type the parameter to match the column.
- **Foreign key checks:** deleting a parent row checks every referencing table; without an index on the child column, each parent delete scans the child table.
- **Online indexes:** `CREATE INDEX ... WITH (ONLINE = ON)`; confirm in production `sys.indexes`.
- **Interactive ORM transactions** (Prisma defaults to 5 s) roll back long steps while holding locks; set an explicit timeout and keep each step small.

## DynamoDB and S3

- **DynamoDB:** rate-limit `BatchWriteItem` with a token bucket (for example 250 items/s), retry `UnprocessedItems` with jittered backoff, and count with `Select.COUNT`. Deletes still flow through any stream; add `FilterCriteria` to Lambda event-source mappings that ignore REMOVE records.
- **S3:** versioned buckets keep old versions after a plain delete; delete versions page by page (at most 1,000 per `DeleteObjects`), pause between calls, and don't hold a database transaction open across S3 calls.

## ORMs and generated code

- **ORM derived deletes** (Spring Data `deleteByWorkspaceId`, JPA `em.remove` loops) load every entity and delete one row at a time, firing cascades and triggers per row. Use bulk `@Modifying` or native `DELETE` statements.
- **Hibernate Envers audit tables** are often created by `ddl-auto` after Flyway runs, so their indexes can't come from Flyway on a brand-new database; create them by hand there and verify with `SHOW INDEX`.
- **Repository paths that publish events:** if a repository delete also emits an event (for example a GES data-sync event), a bulk SQL delete silently skips it; keep those rows on the repository path.
- **Generated database code** (jOOQ models, Prisma schema) must be regenerated when a migration adds an index or table; CI often verifies it.

## Kafka consumer defaults by library

| Library | New group starts at | Slow-handler behaviour | Fix |
|---|---|---|---|
| JVM `platform-lifecycle` `DefaultConsumer` | latest | one thread per pod, batch ack, up to 500 records per poll, 5-minute `max.poll.interval`; a slow handler is evicted and the batch redelivered to another pod, which runs the same delete concurrently | hand off and return, or `maxPollRecords=1`, per-record ack, and an interval above the worst case |
| Go `Workiva/lifecycle` | latest | heartbeats in the background; one record at a time per pod, so concurrency grows with pod count | cross-pod cap |
| Python `w-platform-lifecycle` | latest (set explicitly with `auto.offset.reset`) | `handler_timeout` publishes FAILED; check `handler_cancelled()` between batches | nest budgets: work budget < handler timeout < poll interval |
| TypeScript `@workiva/platform-lifecycle` (kafkajs) | latest | `rebalanceTimeout` 60 s: a long handler during scaling is redelivered | hand off to a worker |

A consumer that explicitly sets an earliest offset (for example `withOffsetEarliest()`) replays every retained event when first enabled; remove it.

## Counting

- Count on a read replica, and only for dry runs. For a real delete, sum the rows each batch deleted.
- Before adding an index for the delete path, check whether the lookup is needed at all (see [Inactive-workspace optimizations](#inactive-workspace-optimizations): one walk by ownership key often covers it), then look for a path through existing indexes: child rows via the parent's indexed foreign key, a primary key derived from the parent (verify how the writing code sets it: for example a copy record keyed by the copied item's own id), or one scan per deletion request whose result (for example the workspace's user IDs) is saved in the request's progress. Each new index costs a migration, a pre-enablement check, and write overhead forever.
- Failing those, prefer a primary-key walk of the whole table to a new index. Page by primary key with a fixed page size (`WHERE id > :cursor ORDER BY id LIMIT 5000`, filtering on the owner column in the query or in code, verified with `EXPLAIN` to scan at most one page per statement), using plain non-locking reads on the replica when there is one, and save the cursor in the request's progress so the walk spans runs. Count scanned rows, not just deleted ones, against the run's budget and pacing. In Postgres without a primary key, walk `ctid` ranges (`WHERE ctid >= '(n,0)' AND ctid < '(m,0)'`, a TID range scan from Postgres 14). Keep an index only where the walk can't finish: no persisted cursor (the deletion runs in the consumer with a time budget) and one walk doesn't fit that budget. State the table size and the walk's expected duration in the PR, and add a "Before enabling" step to check `table_rows` and time one walk in a dev environment. Dry runs over a walked table report an approximate count (or none) within a time budget; never add an index for an exact count.
- Add indexes for the delete path only, never for a count or a one-off check. A check that confirms an assumption runs once by hand on the replica, off-peak, even if it reads the whole table. Where an exact count would need an extra index, cap it (`SELECT COUNT(*) FROM (SELECT 1 ... LIMIT 10001) x`, reported as "10000+") or estimate from rows reachable through an existing index, and mark it approximate in the event details.
- A count built from a delete's `WHERE` clause inherits its scans: fix the delete's predicates first.

## Before enabling

Put these in the PR's `## Database safety` section as a "Before enabling" list, adapted to the service:

- Every new index, if any, is applied and verified in production (`SHOW INDEX`, `\d`, `sys.indexes`), and the consumer refuses to start without it.
- Each data assumption the deletion relies on (for example that every related row belongs to its parent's workspace, or that a key is derived from its parent) has a one-off check query, run on the replica, off-peak, with the expected result.
- `binlog_format` is ROW or MIXED wherever purges run at READ COMMITTED.
- The read-replica endpoint used for dry runs is configured in every environment.
- Queries tested only on H2 or mocks have been run once against the real engine in a dev environment, with `EXPLAIN` on the delete and count queries.
- Enable one environment at a time, off-peak, dry runs first, with replica-lag and lock-wait alerts in place.
