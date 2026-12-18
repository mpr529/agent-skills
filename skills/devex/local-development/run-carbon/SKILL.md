---
name: run-carbon
description: >-
  Starts local carbon inventory development: grc-evergreen JVM on :9091 plus
  sus-management-frontend Vite in localbackend mode on :8080. Resolves repo
  paths (asks if missing), asks git source (current branches default, latest
  master, or PR checkouts), keeps the database unless the user explicitly
  resets, mints a real service JWT via iam :8001 for blob-storage :19090, and
  deconflicts overlapping local runs via ~/.run-carbon. Use when
  the user says run-carbon, run carbon, stand up the carbon stack, run
  grc-evergreen locally with sus-management-frontend, or make startLocal
  against a local backend. Also use when review-and-qa-time needs a local
  stack instead of a reserved evergreen instance.
metadata:
  owner: mikepray-wk
  version: "1.1.1"
---

# Run carbon

Stand up **grc-evergreen** (JVM) and **sus-management-frontend** (Vite `localbackend`) for carbon inventory work. Do not wait on a full wk-local `grc-phoenix-dev` launch; Kafka Connect routinely fails. Use host Postgres, Redis, and LocalStack instead. Do not deploy to a numbered `grc-evergreen` instance.

## Caller

| Who invoked this skill | Deconfliction |
|------------------------|---------------|
| The user, directly (`/run-carbon`) | **Default.** If `~/.run-carbon` shows an active run, tell the user and ask whether to kill those PIDs. Do **not** wait or poll. |
| `review-and-qa-time` | Do **not** ask to kill. Exponential-backoff poll until the previous run finishes, or 30 minutes, then kill those PIDs and take over. See that skill. |

If `review-and-qa-time` (or its prompt) is following this skill, treat the caller as `review-and-qa-time`. Otherwise treat the caller as `run-carbon`.

## 1. Resolve repos

Prefer the workspace, then these fallbacks:

| Role | Typical paths |
|------|----------------|
| Backend | `$WORKSPACE/grc-evergreen`, `~/repos/sus/grc-evergreen`, `~/repos/grc-evergreen` |
| Frontend | `$WORKSPACE/_sus-management-frontend`, `~/repos/sus/_sus-management-frontend`, sibling `sus-management-frontend` |
| wk-local (optional) | `~/repos/wk-local` |

Confirm `Makefile` + `.env-local-jvm` in backend and `Makefile` with `startLocal` in frontend.

If either repo is missing, **ask the user where it is**. Offer the typical paths as options and let them type a path. Do not invent a location or continue without both repos.

## 2. Git source

If the user already gave PR URLs/numbers or said master vs current branches, honor that and skip this question.

Otherwise `AskQuestion`:

- Prompt: **Git source for this run?**
- Options:
  1. **Use current local branches (default)**
  2. **Pull latest master on both repos**
  3. **Check out PRs first** (paste in the chat)
- Default: current local branches

Treat silence, "ok", "just run it", or no answer as **current local branches**. If `AskQuestion` is unavailable, ask in chat.

**Current branches:** leave checkouts as-is.

**Latest master:** if a repo is dirty, stop and say so. Else `git fetch origin master && git checkout master && git pull`.

**PRs:** if URLs/numbers were not in the message, ask for them (backend and/or frontend). From each repo: `gh pr checkout <n>`. Dirty tree → stop. One PR → checkout that repo only; leave the other on its current branch.

Do not commit, push, or open a PR as part of this skill.

## 3. Database (default keep)

`AskQuestion` has **no timeout** and blocks forever. You cannot auto-select after a few seconds. Do **not** use it for this prompt.

Keep existing data unless this message (or an earlier turn in this chat) explicitly chose **Yes** / reset / `db.gen.fresh`.

Treat silence, "ok", "just run it", or no answer as **No**. Announce that you are keeping existing data.

**No (default):** leave Postgres as-is. If the JVM later fails on missing schema, tell the user and offer `make db.gen.fresh`.

**Yes:** from `grc-evergreen`:

```bash
make db.gen.fresh
```

That resets and remigrates, then regenerates jOOQ. Do not commit generated `assurance-catalog-db` / pgvector routine files. Only run this when the user explicitly chose Yes.

## 4. Deconflict `~/.run-carbon`

Before touching `:8080` / `:9091`, read `$HOME/.run-carbon` (a small text lock file in the user's home directory).

### Lock file format

Overwrite the whole file (do not append). `key=value` lines, no spaces around `=`:

```
caller=run-carbon
session=mike.pray run-carbon 2026-11-09
started=2026-11-09T23:15:00Z
backend_pid=12345
frontend_pid=67890
extra_pids=11111,22222
```

| Field | Meaning |
|-------|---------|
| `caller` | `run-carbon` (direct) or `review-and-qa-time` |
| `session` | Inferred descriptor (see below) |
| `started` | UTC ISO-8601 time this stack was started |
| `backend_pid` | Listener on `:9091` |
| `frontend_pid` | Listener on `:8080` |
| `extra_pids` | Optional comma-separated `make` / `pnpm` parents and `:5006` debug PID |

**Infer `session`** in this order:

1. Cursor chat title or agent session name, if the runtime exposes one
2. Else `caller` plus ticket IDs and/or `owner/repo#pr` from the current prompt
3. Else `$(whoami)` plus this agent process PID plus the UTC date

### Active vs stale

A recorded PID is **alive** when `kill -0 PID` succeeds.

- **Active:** the file exists **and** at least one of `backend_pid`, `frontend_pid`, or `extra_pids` is alive.
- **Stale or absent:** missing file, unreadable file, or every recorded PID is dead. Delete a stale file and continue. Do not ask or wait.

Do **not** kill Postgres, Redis, or LocalStack for deconfliction.

### Direct `/run-carbon` (user is the caller)

If the lock is **active**, tell the user the previous `session`, `started`, `caller`, and PIDs. `AskQuestion`:

- Prompt: **A local carbon stack is already running. Kill those processes and start this run?**
- Options:
  1. **Kill those processes and start this run**
  2. **Leave them running and stop** (default)

Treat silence, "no", or no answer as **leave them running and stop**. Stop without killing and without starting a new stack.

If they chose kill: SIGTERM the recorded PIDs, wait 1s, SIGKILL any that remain, delete `$HOME/.run-carbon`, then continue.

**Do not poll or wait** for the previous run to finish when the user invoked this skill directly.

### `review-and-qa-time` caller

Do not ask the user whether to kill. Follow the wait / 30-minute takeover rules in `review-and-qa-time` (exponential backoff, then kill recorded PIDs and take over).

## 5. App ports (`:8080`, `:9091`)

Before building or starting, both ports must be free. `lsof -nP -iTCP:PORT -sTCP:LISTEN` plus `ps -p PID -ww -o pid=,command=`.

Skip this auto-kill when section 4 still has an **active** lock you were told to leave running (you should already have stopped).

| Port | Ours if command/cwd matches | Not ours |
|------|-----------------------------|----------|
| `:8080` | `vite --mode localbackend`, `start:localbackend`, path contains `sus-management-frontend` | anything else, or unidentified |
| `:9091` | `grc-evergreen.jar`, `scripts/run_server.sh`, `make svc.run.wk-local`, java cmdline contains `grc-evergreen` | anything else, or unidentified |

- **Free:** continue.
- **Ours** (including another checkout/version of those apps): kill the listener PID (and its `make`/`pnpm` parent if needed). Wait 1s. If still listening, `kill -9`. Recheck. Also drop `:5006` if it was that JVM's debug port.
- **Not ours, unidentified, or still listening after kill:** **stop**. Report PID, user, and full command. Do not start on another port.

Do **not** reuse an already-ready JVM or Vite. Do **not** kill Postgres/Redis/LocalStack for this step.

## 6. Dependencies (idempotent)

Check ports; start only what is down. Do not `docker run` a name that already exists (`Conflict` means start the existing container).

| Need | Host | How |
|------|------|-----|
| Postgres | `localhost:5433` | If down: `postgres:16`, name `wk-local-grc-postgres`, `POSTGRES_USER=postgres`, `POSTGRES_PASSWORD=password`, `POSTGRES_MULTIPLE_DATABASES=insight,data_hub,assurance_catalog_v2`, init scripts from `grc-evergreen/.wk-local/postgres` |
| Redis | `localhost:6385` | If down: `redis:7.4.0-alpine` with `--requirepass password` |
| LocalStack S3 | `localhost:4566` | If down: `localstack/localstack:4.1.0`, name `wk-local-localstack-standalone`, `-p 127.0.0.1:4566:4566`, `SERVICES=s3,sqs,dynamodb,ses,kms`. If name conflict: `docker start wk-local-localstack-standalone` |
| iam-service | `localhost:8001` | Required for a real grc-evergreen **service JWT** (`make tools.jwt.docker`). Carbon inventory calc / parquet uploads call **blob-storage**, which rejects emulated or placeholder tokens. |
| blob-storage | `localhost:19090` | Required for sustainability calc results (`sus-calc-run_*` POSTs to `/s/blob-storage/...`). Often already running as `wk-local-blob-storage` from an older wk-local session. Reuse it; do not start a second instance on another port. |
| NATS (blob dep) | `wk-local-nats` on `wk-local_default` | Blob expects hostname `nats` on the compose network. Standalone `wk-local-nats` usually has alias `nats` already. |

**LocalStack DNS for blob:** `wk-local-blob-storage` reaches S3/SQS at `http://localstack:4566` inside Docker. The standalone container is often named `wk-local-localstack-standalone` **without** a `localstack` alias on `wk-local_default`, which makes blob crash on restart (`lookup localstack: no such host`). After any manual reconnect of LocalStack to `wk-local_default`, re-apply the alias (see recovery below).

**iam first.** Do **not** run `make tools.jwt.docker` until `http://localhost:8001/_wk/ready` is **200**. If it is not, start wk-local's **auth** stack from `grc-evergreen` (no grc-evergreen container; host JVM still uses `:9091`):

```bash
make svc.wk-local.start-dev WK_LOCAL_DIR=/path/to/wk-local
```

Poll `http://localhost:8001/_wk/ready` until **200**. Kafka Connect may fail or hang in full `grc-phoenix-dev`; keep polling `:8001` anyway — iam-service often comes up without waiting on Connect. If wk-local is already launched in another terminal, `cd $WK_LOCAL_DIR && go run main.go add-feature auth` works only when that wk-local process is still running.

**Blob readiness** (after iam is 200). A listening `:19090` is not enough. Poll with a short timeout (hung JVM accepts TCP then never responds):

```bash
curl -sf --max-time 3 -o /dev/null -w "%{http_code}\n" http://localhost:19090/_wk/ready
```

**200** = healthy. **Timeout or non-200** → run [Blob-storage recovery](#blob-storage-recovery) before starting the JVM. Recovery must **not** mint a JWT; mint in section 7 after both `:8001` and `:19090` are 200.

After LocalStack is healthy (`curl -sf http://localhost:4566/_localstack/health`):

```bash
AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_DEFAULT_REGION=us-east-1 \
  aws --endpoint-url=http://localhost:4566 s3api create-bucket \
  --bucket emission-factor-ref-files-bucket
```

A successful create **or** `BucketAlreadyOwnedByYou` / existing Location is fine. Missing LocalStack is the usual cause of:

`Unable to execute HTTP request: Connect to http://localhost:4566 failed`

**Blob LocalStack resources** (host `aws` against `:4566`; idempotent):

```bash
AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_DEFAULT_REGION=us-east-1 \
  aws --endpoint-url=http://localhost:4566 s3api create-bucket --bucket fake-blob-storage-bucket
AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_DEFAULT_REGION=us-east-1 \
  aws --endpoint-url=http://localhost:4566 sqs create-queue --queue-name blob-storage-isq
AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_DEFAULT_REGION=us-east-1 \
  aws --endpoint-url=http://localhost:4566 sqs create-queue --queue-name blob-storage-bsq
```

Ignore errors that mean the bucket or queue already exists.

### Blob-storage recovery

Use when `/_wk/ready` on `:19090` **times out** or blob container is **Exited**. Check logs: `docker logs wk-local-blob-storage --tail 40`.

1. **LocalStack alias** on `wk-local_default` (container name may vary; use `docker ps` for LocalStack):

   ```bash
   docker network disconnect wk-local_default wk-local-localstack-standalone 2>/dev/null || true
   docker network connect --alias localstack wk-local_default wk-local-localstack-standalone
   ```

2. Run the **blob LocalStack resources** commands above.

3. **Start or restart** blob: `docker start wk-local-blob-storage` or `docker restart wk-local-blob-storage`.

4. Poll `http://localhost:19090/_wk/ready` until **200** (use `--max-time 3`).

Do **not** run `make tools.jwt.docker` from recovery. Mint the token in section 7 after `:8001/_wk/ready` is **200**.

Prefer `docker compose up -d localstack blob-storage bs-localstack-init` from `WK_LOCAL_DIR` when the user already uses full wk-local compose; that keeps `localstack` DNS and init in sync. Do not run a second blob on another port if `wk-local-blob-storage` already owns `:19090`.

Do **not** wait on a full `grc-phoenix` stack or on Kafka Connect succeeding. **Do** ensure `:8001` and (for calc/upload flows) `:19090` **`/_wk/ready` = 200** before starting the JVM.

## 7. Backend JVM (`:9091`)

From `grc-evergreen`:

1. Jar at `modules/manager/grc-manager/build/libs/grc-evergreen.jar`. If missing or stale vs this branch, build:

   ```bash
   ./gradlew :modules:manager:grc-manager:bootJar -x test
   ```

   If compile fails on stale DGS types (`TrialBalanceFact` / `Unresolved reference 'graphql'`), regenerate then rebuild:

   ```bash
   ./gradlew :modules:platform:evergreen-platform-graphql:generateJava \
     :modules:manager:grc-manager:clean \
     :modules:manager:grc-manager:generateJava --rerun-tasks
   ./gradlew :modules:manager:grc-manager:bootJar -x test
   ```

2. Mint the service token, then start in background:

   ```bash
   make tools.jwt.docker
   make svc.run.wk-local
   ```

   `tools.jwt.docker` POSTs to `http://localhost:8001/api/v1/external-oidc/token` and writes `tmp/sa-token`. Run it only after `:8001/_wk/ready` is **200**. **Must succeed** before `svc.run.wk-local`. Never use `make -o tools.jwt.docker` or a placeholder `tmp/sa-token` (for example `dummy-local-token`) — blob-storage returns **401 Unauthorized** on inventory calc uploads. If mint fails because iam is down, go back to section 6 and start auth; do not start the JVM.

   This sources `.env-local-jvm` (port 9091, Postgres 5433, Redis 6385, blob at `:19090`). Poll `http://localhost:9091/_wk/ready` until `200`.

   If downstream calls later fail with **401** to blob-storage, first confirm blob `/_wk/ready` is **200** (timeouts are a dead/hung blob, not a token issue). If blob is healthy, rerun `make tools.jwt.docker` (no JVM restart required for token refresh).

Do not use `make svc.run` (emulated, wrong ports) unless the user asks.

## 8. Frontend (`:8080`)

**Always `pnpm install` and `pnpm build` at the frontend repo root before `make startLocal`.** Starting Vite first leaves missing workspace deps (`@apollo/client`, `hoist-non-react-statics`).

From the frontend repo:

```bash
pnpm install
pnpm build
```

Then:

```bash
make startLocal
```

If start fails with `Port 8080 is already in use`, re-run section 5. If it is still another process, stop and report it.

Poll `http://localhost:8080/?mockAuth=true` for `200`. Node engine warnings (`wanted >=24.11`) are non-blocking unless install/build fails.

## 9. Record the lock

After both processes are up, write `$HOME/.run-carbon` (atomic: write `$HOME/.run-carbon.tmp` then `mv`). Fill `caller`, `session`, `started` (now, UTC), `backend_pid` from `lsof` on `:9091`, `frontend_pid` from `lsof` on `:8080`, and `extra_pids` for `make`/`pnpm` parents and `:5006` if present.

Direct `/run-carbon` **leaves this file in place** after the report — the stack is meant to keep running.

`review-and-qa-time` **must delete the file** (and stop the PIDs it started) when that invocation finishes. See that skill.

## 10. Report

Tell the user:

- Frontend: http://localhost:8080/?mockAuth=true
- Backend ready: http://localhost:9091/_wk/ready
- Git: current branches **or** master **or** which PRs were checked out
- DB: kept as-is **or** reset via `db.gen.fresh`
- LocalStack: `:4566` + `emission-factor-ref-files-bucket` (+ `fake-blob-storage-bucket` when calc uploads are in scope)
- Service JWT: minted via `make tools.jwt.docker` (iam :8001); say if `:8001` was down and how auth was started
- Blob-storage: `:19090/_wk/ready` (200 = OK; timeout = blob recovery; 401 with healthy blob = rerun JWT mint)
- Lock: `$HOME/.run-carbon` (`session`, `started`, PIDs)

Do not commit, push, or open a PR as part of this skill.
