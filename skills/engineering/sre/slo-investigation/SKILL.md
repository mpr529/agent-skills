---
name: slo-investigation
description: >-
  Use when the user explicitly invokes `slo-investigation` or asks for
  this Datadog SLO investigation workflow—avoid loading otherwise to limit context.
  Investigates Datadog SLOs by producing a structured RCA narrative. For breached or
  flaky SLOs, env comparison, or dependency tracing without relying on Logs.
metadata:
  domain: sre
  version: "1.0"
---

# Datadog SLO investigation

## Purpose

Produce the **Mandatory report** (below) for every investigation so outputs stay comparable. **Prefer the Strands `datadog_api_call` tool** from `datadog_tools.py` in the sre-ai Strands agent (authenticated HTTP to the same Datadog REST paths documented below). Use direct **REST**/curl only when that tool is unavailable. **history** is authoritative for breach state, not monitor OK/breached alone.

## Quick path (efficient order)

Follow this sequence unless the task is **bulk breach inventory** (then start at **step 0**).

| Step | Do this | Skip or defer when |
|------|---------|---------------------|
| **A** | Resolve SLO by **exact** `name` → record `id`, tags, embedded `query` | — |
| **B** | Classify SLI from **numerator/denominator** metric names | — |
| **C** | `GET /api/v1/slo/{id}/history` for authoritative state, volumes, errors | Never substitute monitor state |
| **D** | Metrics: bad slice, `by {status/outcome/error}`, timing, latency p95/p99 | — |
| **E** | Deploy/version: `by {version}` → spans `image_tag` → **Events API** (step 5) | Row already filled and stable |
| **F** | Spans: build query like Explorer; **coincidence rule** for primary signature | APM gap (step 6) or user forbids |
| **G** | K8s usage vs request, OOM signals (step 7) | History OK and no infra angle |
| **H** | Escalation: monitor `message`, tags, OpsGenie if key available (step 9) | — |

**Bulk triage (many SLOs):** Use **step 0** pagination first; do **not** call `history` per SLO until you narrow the list.

## Report hygiene (fast to read)

Readers need **why the SLO failed** and **what to do** in **under a minute**.

- **BLUF:** **### Key findings** first, **≤6 bullets**, no preamble—then **### Root cause analysis** and **### Recommended next steps** immediately (before Escalation and evidence tables) so the answer and actions sit at the top of the report. **Each Key Finding bullet must end with one inline Datadog link** (Metrics Explorer, Trace Explorer, or SLO page — constructed from the **Dashboard reference** URL templates) that directly visualises the claim in that bullet. Build the link from data already fetched (SLO id, metric names, service/env tags, epoch window). All Datadog links belong inline in the section where the claim is made — do not collect links in a separate References section.
- **Tables** for env/state, counts, windows; **one row per env** (or per **`env` × `service`** when names collide). Dup SLO names and APM gaps go in **Notes** or one bullet—not an essay.
- **Root cause:** **### Root cause analysis** uses the template’s subsections (primary bottleneck → causal chain → related-ops table → synthesis → integrated narrative). One-sentence **executive hook** at the start; do **not** compress to ≤5 sentences when spans/metrics support depth. **Each numbered step in the causal chain that has a supporting signal must end with an inline Datadog link** (Trace Explorer for timeout/error spans, Metrics Explorer for 5xx shape, SLO page for SLI degradation, K8s Pods Overview for infra) — constructed from the Dashboard reference URL templates exactly as required for Key findings bullets.
- **Blast radius:** If metrics/spans expose `customer_id` / `tenant_id` (or equivalents), aggregate bad events **by {…}**. If **N ≥ 2**, state impact across tenants and whether one tenant dominates (e.g. top ≤40% of bad events); else **`N/A`**—do not invent.
- **Error signature:** After a bad-event or 5xx series over the SLO window, add **`Errors: [..XX..X..]`** (`.` quiet, **`X`** burst; ~12h or ~1h buckets; note bucket in **Details** if non-obvious).
- **Traces:** Embed trace links (`[trace <id>](DD_APP_BASE/apm/trace/<trace_id>)`) inline in **What the data shows** or the relevant **Root cause analysis** subsection. **Key findings** = primary failure pattern, not every span field.
- **Escalation:** Always **### Escalation / ownership** (Slack + OpsGenie for primary and dependency when RCA crosses services).
- **Omit** empty sections: skip **Time alignment** if obvious; drop **Details** if nothing long remains.

## Prerequisites

| Topic | Requirement |
|-------|----------------|
| **Auth** | **API key + Application key** ([authentication](https://docs.datadoghq.com/api/latest/authentication/)): read values from the environment variables **`DD_API_KEY`** and **`DD_APP_KEY`** (see **Environment variables** below), and send both headers on every REST call—`DD-API-KEY: <value of DD_API_KEY>` and `DD-APPLICATION-KEY: <value of DD_APP_KEY>`. Keys need scopes for metrics, SLOs, APM/spans, and events as used in this workflow. **Never** use `Authorization: Bearer …` for this skill unless you deliberately switch to a PAT; do not duplicate or swap the two key values. Redact keys in all outputs |
| **Site / API host** | Match org ([API site list](https://docs.datadoghq.com/api/latest/)). **Gov** data → **`api.ddog-gov.com`** when applicable; commercial differs. |
| **Environment variables** | For runs that follow this skill (`skills/wk-slo-investigation/SKILL.md`), **`DD_API_KEY`** and **`DD_APP_KEY`** are **available as environment variables** in the agent or automation context (and may also be set in `~/.env` for `source` in local shells). Executors should use them for Datadog REST without asking the user to paste secrets. |
| **Secrets hygiene** | Never commit, log, or paste key values. |
| **MCP vs REST** | Default **REST** on correct host. Datadog MCP may target wrong site or rate-limit spans—use MCP only when same org/site is confirmed or user requests it. |
| **Data sources** | SLOs, metrics, APM/spans, dashboards, Synthetics, RUM, K8s/hosts, Watchdog, monitors, **Events** ([Events API](https://docs.datadoghq.com/api/latest/events/)). **No** Datadog Logs unless user supplies. |
| **OpsGenie / Slack** | From monitor **`message`** (`@slack-…`, `@opsgenie-…`), SLO/monitor **tags** (`team:`, `wk.cat.maintainer:`, `service:`). `GET /api/v1/monitor/{id}` when user gives monitor link. OpsGenie REST optional (`OPSGENIE_API_KEY` in `~/.env`). **`N/A`** if unknown—do not invent. |
| **Time** | Always **UTC**. |
| **UI base** | **`DD_APP_BASE`** = app origin for same site as API ([site → URL](https://docs.datadoghq.com/getting_started/site/)); e.g. Gov **`https://app.ddog-gov.com`**, US1 commercial **`https://app.datadoghq.com`**. |

**Deep links:**

- Trace: `[trace <id>](DD_APP_BASE/apm/trace/<trace_id>)` ([Trace view](https://docs.datadoghq.com/tracing/trace_explorer/trace_view/))
- SLO: Prefer UI-copied URL; often `DD_APP_BASE/slo/manage?query=<slo_id>&group_by_tag=env` or `DD_APP_BASE/slo/manage/<slo_id>`—if 404, fix base or use tenant path.

## Mandatory report (copy and fill)

Use **`N/A` + one line** when a field cannot be filled (429, permissions, no data). Every **coverage item** (end of this section) must be addressable in the short report—even as a table cell or single bullet.

**Report order (top → bottom):** **Key findings** → **Root cause analysis** → **Recommended next steps** → Escalation → SLO at a glance → What the data shows → Details.


See [references/report-template.md](references/report-template.md) for the full template to copy and fill.

### Coverage checklist (must be satisfiable in the short report)

Group | Items
------|------
**SLO definition** | Good-event rule; authoritative **history** state; low-N / `no_data` if applicable; dup `name` / env disambiguation
**Evidence** | APM ok vs gap; **429 vs 5xx** if relevant; trace **coincidence / primary** when spans drive RCA; Datadog links (SLO + traces)
**Change** | **Deploy / image (UTC)** or **`N/A`** when version/rollback discussed
**People** | **Escalation / ownership** (OpsGenie + Slack, primary + dependency when applicable)
**RCA shape** | Primary bottleneck · causal chain · related-ops table + synthesis · integrated narrative (timeline UTC, deploy vs cause)

Mark **`N/A`** only after reasonable API/span effort.

---

## Datadog tools

When the sre-ai Strands agent loads `datadog_tools.py`, it exposes **`datadog_api_call`** (from `strands` `@tool` / `datadog_tools_list()`)—a single HTTP wrapper over the Datadog REST API. It uses **`requests`**, builds **`https://api.<site>`** from **`DATADOG_SITE`** (default `datadoghq.com`), and sends **`DD-API-KEY`** / **`DD-APPLICATION-KEY`** from **`DATADOG_API_KEY`** and **`DATADOG_APP_KEY`**. If **both** keys are empty, the module registers **no** Datadog tools; use **REST**/curl below with the same paths and query/body shapes.

**Signature (conceptual):** `datadog_api_call(method, path, params=None, body=None)` — `path` must start with `/api/…`. **`body`:** JSON string for `POST`/`PUT`/`PATCH` (e.g. span search). **`params`:** query dict; use bracketed keys as strings (e.g. `"page[size]"`, `"page[number]"`, `filter[from]` for spans) so they match the public API. Responses are returned as text (JSON); very large bodies may be **truncated** to keep context under limits—prefer **narrow** filters, **smaller** `page[size]`, and **shorter** time windows (see the tool docstring in `datadog_tools.py`).

| Workflow need | `datadog_api_call` usage |
|---------------|-------------------------|
| Bulk breach inventory (step 0) | `GET` `path="/api/v1/slo/search"`, `params` e.g. `{"page[size]": 100, "page[number]": 1, …}` — increment `page[number]` until empty; read `data.attributes.slos[]`. |
| Substring / filtered SLO list (step 1) | `GET` `path="/api/v1/slo"`, `params` with `query=<substring>` (and tags if needed) **or** `"/api/v1/slo/search"` with `query` + pagination. Match **exact** `name` in results. |
| Single SLO definition | `GET` `path="/api/v1/slo/{slo_id}"` (no `params` or `{}`). |
| Authoritative history / volumes (step 3) | `GET` `path="/api/v1/slo/{slo_id}/history"`, `params` `{"from_ts": <epoch>, "to_ts": <epoch>}` (UTC seconds). Optional: `target`, `apply_correction` if your org uses them. |
| SLO status (optional beta) | `GET` `path="/api/v2/slo/{slo_id}/status"`, `params` `from_ts`, `to_ts` (epoch). |
| Metrics queries (steps 4, 5, 7) | `GET` `path="/api/v1/query"`, `params` `{"query": "<q>", "from": <epoch>, "to": <epoch>}` — align window with SLO/history. |
| Span list / trace drill (step 6) | `GET` `path="/api/v2/spans/events"`, `params` for `filter[query]`, `filter[from]`, `filter[to]` (ISO-8601 UTC), `page[limit]`, `page[cursor]`, `sort` per [Spans API](https://docs.datadoghq.com/api/latest/spans/). |
| POST span / Explorer search (step 6) | `POST` `path="/api/v2/spans/events/search"`, `body` = JSON string matching **SpansListRequest** (Filter, time bounds, page, sort). |
| Events / K8s deploy stream (steps 5, 7) | `GET` `path="/api/v1/events"`, `params` `start`, `end` (Unix seconds), `tags`, `unaggregated` (e.g. `"true"`), `priority` as needed. |
| Monitor by id (steps 8–9) | `GET` `path="/api/v1/monitor/{monitor_id}"` |
| Monitor search / list | `GET` `path="/api/v1/monitor"`, `params` e.g. `name`, `page_size`, `tags`, `monitor_tags` per [Monitors API](https://docs.datadoghq.com/api/latest/monitors/). **History** remains authoritative for SLO breach. |
| Dashboards / synthetics / hosts (optional) | `GET` `path="/api/v1/dashboard"`, or `"/api/v1/synthetics/tests"`, or `"/api/v1/hosts"` with `params` as in `datadog_tools.py` docstring examples (`filter`, `count`, …). |
| **Escape hatch** | Any other supported endpoint: pass the matching **`method`**, **`path`**, optional **`params`** / **`body`**. |

**Mapping workflow `Tool:` lines:** Any step in this skill that points at a given REST path is implemented with **`datadog_api_call`** and the `params`/`body` in the table. Prefer that over ad hoc **curl** so **auth** and **`DATADOG_SITE`** stay aligned. The **`datadog_api_call`** docstring in `datadog_tools.py` lists additional **`path`/`params`** examples (SLOs, query, events, hosts, etc.).

---

## Investigation workflow

**Prefer tools** from the previous section when available. **REST reference:** `https://api.<site>/…` — use org’s host (Gov: `api.ddog-gov.com`). **Shell:** `curl -g` or quote URLs so `[` in query params is not eaten by zsh.

**Auth (curl):** `curl -sS -g -H "DD-API-KEY: ${DATADOG_API_KEY}" -H "DD-APPLICATION-KEY: ${DATADOG_APP_KEY}" "https://api.<site>/api/v1/…"` — **`DATADOG_API_KEY`** and **`DATADOG_APP_KEY`** should already be set for this skill; if a shell lacks them, `set -a && source ~/.env && set +a` (or equivalent) after defining the vars there.

**Auth (curl):** `curl -sS -g -H "DD-API-KEY: ${DD_API_KEY}" -H "DD-APPLICATION-KEY: ${DD_APP_KEY}" "https://api.<site>/api/v1/…"` — **`DD_API_KEY`** and **`DD_APP_KEY`** should already be set for this skill; if a shell lacks them, `set -a && source ~/.env && set +a` (or equivalent) after defining the vars there.

### 0) Bulk breach inventory

**When:** List/triage **all** breached SLOs at scale—**do not** call `history` per SLO first.

**Tool:** `datadog_api_call("GET", "/api/v1/slo/search", params={"page[size]": 100, "page[number]": …})` — increment `page[number]` until empty.

1. REST equivalent: `GET /api/v1/slo/search?page[size]=100&page[number]=1` — paginate until empty.
2. In `data.attributes.slos[]`, read nested attributes: `name`, `id`, `query`, tags, `overall_status` / `status.state` (`breached`, `no_data`, `ok`—exact names vary by version).
3. De-dupe by `name`; keep `id` for follow-up; subtract already-investigated names.

| Tier | Action | Output |
|------|--------|--------|
| **0** | Search only | Counts; table breached `name`, `id`, env/service from tags |
| **1** | `datadog_api_call("GET", "/api/v1/slo/{slo_id}")` per unique name | SLI family, rule, target, tags—no narrative |
| **2** | Full **Mandatory report** | User-priority or critical/noisy subset |

At **5k+** SLOs, default **0→1** for long tail; **Tier 2** for curated list only.

### 1) Resolve definitions (exact name)

**Tool:** `datadog_api_call("GET", "/api/v1/slo", params={"query": "<string>"})` (or `"/api/v1/slo/search"` with pagination); **filter** returned objects where **`name` equals** user’s exact string.

REST equivalent: `GET /api/v1/slo?query=<string>` — **substring** match.

- **Duplicate display names:** Multiple rows can share `name` (often per `env` or `env`×`service`). **Do not** use `data[0]`. If many exact matches, emit small table (tags, `id`, breach if known) and **confirm row** before `history`/metrics.
- Record per object: `id`, tags, thresholds, embedded `query` / `sli_specification`.

### 2) Classify the SLI (from API text)

**Tool:** `datadog_api_call("GET", "/api/v1/slo/{slo_id}")` to load **`query.numerator`** and **`query.denominator`** (and tags) once `id` is fixed.

Read **`query.numerator`** and **`query.denominator`**. Classify from **`count:<metric>`**:

| Metric pattern | Family | Typical drill metric |
|----------------|--------|----------------------|
| `trace.http.server.request` | Trace HTTP | `sum:trace.http.server.request.hits{…}.as_count()` |
| `trace.frugal.server.request` (or non-HTTP trace ns) | Trace RPC / Frugal | Match SLO namespace |
| `gql.query` | GraphQL | `sum:gql.query{…}.as_count()` |
| Other `count:<metric>` | Other | Per metric docs/tags |

**Good-event rules (state explicitly in report):**

- `http.status_code:2*` in numerator only → **2xx** good.
- `NOT(http.status_code:5* …)` → usually non-5xx good; watch **429**.
- `NOT(http.status_code:5* OR http.status_code:429)` → 5xx and 429 bad; not all 4xx are SLO failures.
- `outcome:success` (GraphQL) → align metrics with `outcome`.

[Trace metrics](https://docs.datadoghq.com/tracing/metrics/metrics_namespace/) — `version` on many trace metrics; may be empty (`N/A`).

### 3) Authoritative breach state

**Tool:** `datadog_api_call("GET", f"/api/v1/slo/{slo_id}/history", params={"from_ts": …, "to_ts": …})` — Unix seconds.

REST equivalent: `GET /api/v1/slo/{id}/history?from_ts=<start>&to_ts=<now>`

- `data.overall.state`, `sli_value`, `errors` (e.g. `INVALID_DENOMINATOR_ERROR`).
- `series.numerator.sum` / `denominator.sum` for volume.
- **Low N:** denominator very small (e.g. **below ~200**) → call out noisy SLI.
- Burn-rate monitor **OK** can coexist with **history breached**—trust **history**.

### 4) Metrics: failure shape (before spans)

**Tool:** `datadog_api_call("GET", "/api/v1/query", params={"query": <q>, "from": <epoch>, "to": <epoch>})` for each series; align window with SLO/history.

1. Map SLO `count:` → `sum:…hits{same filters}.as_count()` (or documented equivalent).
2. Narrow with SLO tags: `service`, `env`, `resource_name`, `gql.operation.name`, etc.
3. `by {http.status_code}`, `by {outcome}`, `by {error.type}` when tags exist; surface **429** vs **5xx** if numerator excludes 429.
4. **Timing:** pointlists on bad series over breach window.
5. **Latency RCA:** `p95`/`p99` on `trace.http.server.request` and `trace.frugal.*` for culprit resource—breach window vs **7–14d** baseline for step changes. Frugal: add bad/error counts on same upstream `service` when tagged.
6. **Correlated SLOs (optional):** `slo/search` or `slo?query=` for other breaches same window on same service/team—supports “all N SLOs fail together.” **`N/A`** if out of scope.

### 5) Version and deploy identity

**Tool:** `GET /api/v1/query` via `datadog_api_call` for **`sum:… by {version}.as_count()`** (and related breakdowns); `GET /api/v1/events` for deploy timelines (see **Deployment information** below).

**Primary:** `sum:<same_trace_metric>.hits{…} by {version}.as_count()` over **1–14d**; GraphQL: `sum:gql.query{…} by {version}.as_count()`.

**If `version` missing:**

1. Try alternate trace namespace (HTTP vs Frugal often differ).
2. Spans: `datadog_api_call("POST", "/api/v2/spans/events/search", body=…)` — `image_tag`, `custom.service.version`.
3. **Kubernetes Events** (below) for **`Deploy / image (UTC)`**.

**Cutover:** first non-zero hour of newest real version line or image from events; ~1h resolution.

#### Deployment information (Events API)

**When:** Filling **`Deploy / image (UTC)`** or anchoring rollback to clock time.

**Tool:** `datadog_api_call("GET", "/api/v1/events", params={"start": …, "end": …, "tags": "kube_deployment:<dep>", "unaggregated": "true", …})` — window **7–14d**; widen if needed.

1. Resolve workload: SLO `service:` tag → often **`kube_deployment`** short name; add `kube_namespace`, `cluster_name`, etc. if collisions.
2. REST equivalent: `GET /api/v1/events?start=<unix>&end=<unix>&tags=kube_deployment:<dep>&unaggregated=true`
3. Parse: `date_happened` (UTC), `title`, `text`, `tags`; look for Pulling/Pulled/Started + `repository:tag`.
4. Match to metric `version` or image under investigation.
5. Table cell: **`{repo}:{tag} · first ~ISO8601Z`** from earliest matching event. If capped (~1000 events), note “first seen in sample” or narrow tags / open Events in UI.
6. **`N/A`:** no mapping, permissions, empty window—no guessing.

Mirror one-line version/deploy in **Key findings** or **Root cause analysis** when it drives the story.

### 6) APM spans / traces

**Tools:** Broad search → `datadog_api_call("POST", "/api/v2/spans/events/search", body=…)` with body matching **SpansListRequest** (Explorer-shaped `filter`). Simple queries / `trace_id` drill → `GET /api/v2/spans/events` with `params` for `filter[…]`, `page[limit]`, `page[cursor]`, `sort` (ISO-8601 UTC time bounds in `filter[from]` / `filter[to]`).

1. **Query:** `service`, `env`, `resource_name`, `@http.status_code`, `status:error`, GQL op, etc.
   - **HTTP:** After you know `resource_name`, add **`operation_name:http.server.request`** for **server entry** span. Errors often live on entry span—`resource_name` alone may return 0. Example shape:
     `env:<e> service:<s> resource_name:"<verb> /path/{param}" operation_name:http.server.request status:error`
   - Match Explorer token order; widen `filter[from]`/`filter[to]`; URL-encode `{` `}`; try wildcards if 0 hits; confirm **Gov vs commercial** site.
2. **APM gap:** Broad query (`service:X` or `service:X env:Y`) → **0 hits** but trace metrics non-zero → report **`APM span gap`**; RCA from metrics/Synthetics/RUM/K8s/non-DD logs only.
3. **Per `trace_id`:** `datadog_api_call` to `GET /api/v2/spans/events` with `filter[query]=trace_id:<id>`, `page[limit]=~200`, `sort` descending by time; same path/params as **curl**-style in Spans API. List `status:error` spans with `service`, `operation_name`, `resource_name`, `attributes.error`, `custom.http`, `custom.peer`.

**Primary failure = coincidence across traces**

- Build **`failure_signature`** from non-entry errors: `attributes.error.type`, `peer.service`, first line of exception from **`custom.events`**, **Internal** `resource_name`.
- **≥2 traces** with same signature → **primary**; cite **two+** `trace_id` links. Different signatures on first two traces → **keep sampling** (pagination, limit, time narrow) until one signature hits ≥2 traces.
- **Outliers:** other signatures—link separately; do not merge into primary without evidence.
- **Cap:** ~15–20 drilled traces if throttling; then “primary not confirmed by coincidence” + metrics + single-trace caveats.

**Span roles:** `http.server.request` + route = symptom; `http.client.request` = outbound; **Internal** = in-process locus; prefer class+line from `exception.stacktrace`.

**Java / empty `attributes.error`:** Parse **`attributes.custom.events`** (often JSON array, `name":"exception"`, `exception.message` / `exception.stacktrace`); check `custom.span_events`.

#### Deep RCA from spans (latency, DB tier, RPC)

**When:** Latency SLO or slow + 5xx/timeouts.

1. Sort all spans in trace by **`duration`** desc; top **Internal** / `*Repository*` / outbound client spans (redact IDs in URLs).
2. **Primary bottleneck:** Longest consistent Internal (or DB client) span across **≥2 traces**.
3. **SQL bridge:** JPA/repo names → likely SQL shape; **inferred** vs **confirmed**.
4. **Timeout/retry:** Caller error/timeout while callee OK; duplicate outbound spans; exception text.
5. **DB tier vs one query:** Many distinct store/repo spans elevated together or correlated SLOs → **shared tier** in synthesis; single hot span → narrower cause.
6. **Timeline + deploy:** Step-changes backward from breach; Events on victim + dependency; **correlation ≠ causation**.

**Naming traps:** Metric `resource_name` globs vs span strings (case/format). If 0 hits: service + path fragment, `status:error` + route from metrics. **`@http.status_code`** may miss while **`custom.http.status_code`** is 500—use `status:error` + `operation_name:http.server.request`, read **`attributes.custom.http`**.

**Payload note:** `attributes.tags` often **list** of `key:value` strings. **`version`** may be on spans as `image_tag` / `custom.version` but missing on metrics—report both when useful.

**Rate limits:** On **429**, backoff **60s+**; prefer fewer heavy **metrics** calls over many span searches.

### 7) Kubernetes and resource correlation

**When:** History **breached** or material **5xx**—align infra to failure buckets.

**Tools:** `GET /api/v1/query` via `datadog_api_call` for `kubernetes.*` series; `GET /api/v1/events` for OOM / rollout / eviction signals (same tag patterns as step 5).

**Workiva cluster convention:** **CPU limits not configured**—use **CPU requests** as baseline, not caps. **Memory request = memory limit**—either `kubernetes.memory.requests` or `limits` for ceiling math (prefer **requests** in prose: “usage vs request (request = limit)”). Do **not** use **`kubernetes.cpu.limits`** for throttling story—use **usage vs request** and node behavior.

**Metrics** (same tags: `kube_deployment`, `kube_namespace`, `kube_cluster_name`, `env`, …):

- Memory: `avg:kubernetes.memory.usage{…}`, **`max:`** over window; ceiling `avg:kubernetes.memory.requests{…}` (optional `limits` to confirm parity).
- CPU: `avg:kubernetes.cpu.usage.total{…}` (often nanocores → ÷1e9 cores); compare to `avg:kubernetes.cpu.requests{…}`. Sustained **usage ≫ request** → CPU pressure. No series → verify metric name in UI for integration.

**Headroom:** Memory **usage ÷ request** (~85–90% tight, ~95%+ likely pressure unless contradicted). **CPU:** usage vs request only—no CPU limit ratio.

#### OOM and OOM-adjacent

1. **Preferred:** `kubernetes_state.container.status_report.count.waiting{reason:oomkilled,kube_deployment:<dep>,…}` — non-zero or step after deploy; **`N/A`** if empty (widen to namespace or use Events).
2. `sum:kubernetes_state.container.status_report.count.waiting{kube_deployment:<dep>*} by {reason}.as_count()` — inspect `oomkilled` bucket.
3. **Events:** same `kube_deployment` filter—`OOMKilled`, `oom`, evicted, memory in `text`/`title`; `date_happened` for timing.
4. **Traces/logs (if allowed):** `OutOfMemoryError`, `Killed`, exit codes—do not claim OOM from usage alone if state/events silent.

**503 / Service Unavailable:** Pull usage + request series for workload; state whether usage tracks outage; memory headroom, CPU vs request, OOM—**supporting** only; traces win for exception class.

**Other events:** Rollout, Evicted, FailedScheduling, Unhealthy—same Events API; image/UTC for SLO table → **step 5**.

Summarize overlap of bad metrics and deploy/churn in **Time alignment** (or **Details**) when useful.

### 8) Monitors (optional)

**Tools:** `datadog_api_call("GET", "/api/v1/monitor", params={…})` to search, or `datadog_api_call("GET", "/api/v1/monitor/{id}")` when you have an id. [Monitors API](https://docs.datadoghq.com/api/latest/monitors/) by SLO name / burn_rate, or Events for DatadogMonitor. **Supplementary only**—**history** stays authoritative.

### 9) Escalation — OpsGenie and Slack

**Whenever** you have monitor id, SLO tags, or owning `service`:

1. **Slack / OpsGenie handles:** **`datadog_api_call("GET", "/api/v1/monitor/{id}")`** → **`message`** — verbatim `@slack-*`, `@opsgenie-*`.
2. **Tags:** `team:`, `wk.cat.maintainer:`, `wk.cat.component:` (or equivalents) for Primary row and OpsGenie mapping.
3. **Dependency row:** Repeat for culprit service’s monitors/catalog when RCA crosses services; else **`N/A`** “confirm owner.”
4. **Redaction:** No API keys or personal phones; on-call display name OK for internal handoff.

## Dashboard reference

When an investigation leads to a specific finding, include the relevant dashboard link in the report. Fill all `<…>` placeholders before rendering the link.

**URL parameters — time units vary by dashboard:**
- K8s Pods Overview: `from_ts` / `to_ts` in **epoch seconds**
- Metrics Explorer and Trace Explorer: `from_ts` / `to_ts` in **epoch milliseconds** (seconds × 1000)
- `tpl_var_*` — template variable filters (see per-dashboard notes)

**Rendering:** Always render as a named markdown link — `[<Dashboard name> – <identifier>](<filled URL>)` — so readers can click directly.

| Use case | When to include | Dashboard | URL template | Notes |
|----------|----------------|-----------|--------------|-------|
| **K8s / infra issues** | Any K8s signal present: OOM confirmed or suspected, pod restarts / churn (SIGTERM, exit codes), high CPU or memory pressure, evictions, rollout instability, or 503 burst pattern consistent with pod lifecycle events | K8s Pods Overview per team | `https://app.ddog-gov.com/dashboard/4za-cip-mbv/kubernetes-pods-overview-per-team?fromUser=false&refresh_mode=sliding&tpl_var_team[0]=<TEAM_NAME>&tpl_var_cluster[0]=<ENVIRONMENT>&tpl_var_wk.cat.system[0]=<SYSTEM_NAME>&from_ts=<EPOCH_START>&to_ts=<EPOCH_END>` | `SYSTEM_NAME` = `wk.cat.system` tag, `ENVIRONMENT` = `env` tag, `TEAM_NAME` = `wk.cat.maintainer OR team` tag; fall back to `service:` tag and note substitution |
| **Error rate / 5xx burst shape** | Any breach with material 5xx or 4xx bad events — include to show the status-code and resource breakdown over the investigation window | Metrics Explorer (constructed, two expressions) | `https://app.ddog-gov.com/metric/explorer?exp_metric=<HITS_METRIC>&exp_scope=<SCOPE>,<SUCCESS_FILTER>&exp_agg=sum&exp_group=resource_name,http.status_code&from_ts=<EPOCH_MS_START>&to_ts=<EPOCH_MS_END>&exp_metric_1=<HITS_METRIC>&exp_scope_1=<SCOPE>,<FAILURE_FILTER>&exp_agg_1=sum&exp_group_1=resource_name,http.status_code` | Build **two expressions** in the same Metrics Explorer link — Datadog supports multiple `exp_*` sets with a `_1` suffix for the second: **Expression 1 (succeeding):** `exp_scope` = `<SCOPE>,<SUCCESS_FILTER>` where `SUCCESS_FILTER` comes from the SLO numerator condition (e.g. `http.status_code:2*` for HTTP/Frugal, `outcome:success` for GraphQL). **Expression 2 (failing):** `exp_scope_1` = `<SCOPE>,<FAILURE_FILTER>` where `FAILURE_FILTER` is the bad-event complement (e.g. `http.status_code:5*`, or `http.status_code:429` when 429s are excluded from good events). Both expressions use `exp_group`/`exp_group_1` = `resource_name,http.status_code` (comma-separated) so readers see which operations are succeeding vs failing. `HITS_METRIC` = bare metric name only — **strip any `count:` / `sum:` aggregation prefix** from the SLO query before placing it here (e.g. SLO query `count:graph.user.sync.event` → `exp_metric=graph.user.sync.event`; `count:trace.frugal.server.request.hits` → `exp_metric=trace.frugal.server.request.hits`). The aggregation is set via `exp_agg=sum` separately. `SCOPE` = SLO tag filters without status filter (e.g. `service:graph-history,env:prod`); `from_ts`/`to_ts` in **milliseconds** derived from the SLO history window (step C) — **do not use current time**. For GraphQL swap `http.status_code` for `outcome` in both `exp_group` and the scope filters. |
| **Operation / resource concentration** | A single `resource_name` accounts for ≥50% of bad events — include to show which operation dominates the breach | Metrics Explorer (constructed) | `https://app.ddog-gov.com/metric/explorer?exp_metric=<HITS_METRIC>&exp_scope=<SCOPE>&exp_agg=sum&exp_group=resource_name&from_ts=<EPOCH_MS_START>&to_ts=<EPOCH_MS_END>` | Same parameters as the 5xx burst shape row; only `exp_group` changes to `resource_name`. Include when metrics already show one resource driving ≥50% of errors (e.g. `getCommitLogV2` = 98.6% of 5xx). |
| **APM error signature / Trace Explorer** | APM spans drive the RCA and a primary failure signature is confirmed (≥2 traces with same `custom.error` / `attributes.error`) — include so readers can browse error traces and verify the signature directly | Trace Explorer | `https://app.ddog-gov.com/apm/traces?query=service%3A<SERVICE>%20env%3A<ENV>%20status%3Aerror&from_ts=<EPOCH_MS_START>&to_ts=<EPOCH_MS_END>` | `SERVICE` and `ENV` from SLO tags; `from_ts`/`to_ts` in **milliseconds**; narrow further with `resource_name:<OP>` or `@error.message:<text>` when concentration is already known. **HTTP SLOs:** add `operation_name:http.server.request` to reliably surface server entry spans — errors often live there and may not appear without it (same caveat as step 6). |

---

## Redaction and safety

- Never paste `DD-API-KEY`, `DD-APPLICATION-KEY`, PATs, or other secrets; no unnecessary PII from spans/events.
- Prefer SLO id, trace id, version, exception class, deployment names for handoff.
- Slack workspace URLs and channel handles OK; avoid private on-call detail beyond what OpsGenie UI would show a teammate.
