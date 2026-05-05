---
name: wk-synthetic-investigation
description: >-
  Investigates Datadog Synthetics **browser** test failures only (ignore API, mobile, and other types).
  Considers **enabled** tests only (ignore paused/disabled synthetics). Fetches failed runs
  for a given date window via REST, clusters error messages into root-cause groups and produces a BLUF report
  with root cause first, next steps, and team contacts with Slack links.
  Use when a user asks why synthetic checks failed, which teams to engage after
  a synthetic outage, or to generate a synthetics failure report for a date range.
---

# Datadog Synthetics Failure Investigation
Scope: **browser** tests only, **enabled** (`active: true`) only. Produce the **Mandatory report** below. Root cause first, then next steps, then teams.

## Prerequisites

| Topic | Requirement |
|-------|----------------|
| **Auth** | PAT: metrics, SLO, APM/spans, events as needed. Header: `Authorization: Bearer <token>` only ([PAT docs](https://docs.datadoghq.com/account_management/personal-access-tokens/)). Duplicated `Bearer Bearer` breaks auth. |
| **Site / API host** | Match org ([API site list](https://docs.datadoghq.com/api/latest/)). **Gov** data → **`api.ddog-gov.com`** when applicable; commercial differs. |
| **Secrets** | Search `~/.zshrc`, `~/.zprofile`, and `~/.env` for the token: `grep -E 'DD_.*TOKEN\|DATADOG' ~/.zshrc ~/.zprofile ~/.env 2>/dev/null`. Common names: `DD_GOV_TOKEN`, `GOV_DD_TOKEN`. Never commit or paste tokens. |
| **MCP vs REST** | Default **REST** on correct host. Datadog MCP may target wrong site or rate-limit spans—use MCP only when same org/site is confirmed or user requests it. |
| **Data sources** | SLOs, metrics, APM/spans, dashboards, Synthetics, RUM, K8s/hosts, Watchdog, monitors, **Events** ([Events API](https://docs.datadoghq.com/api/latest/events/)). **No** Datadog Logs unless user supplies. |
| **OpsGenie / Slack** | From monitor **`message`** (`@slack-…`, `@opsgenie-…`), SLO/monitor **tags** (`team:`, `wk.cat.maintainer:`, `service:`). `GET /api/v1/monitor/{id}` when user gives monitor link. OpsGenie REST optional (`OPSGENIE_API_KEY` in `~/.env`). **`N/A`** if unknown—do not invent. |
| **Time** | Always **UTC**. |
| **UI base** | **`DD_APP_BASE`** = app origin for same site as API ([site → URL](https://docs.datadoghq.com/getting_started/site/)); e.g. Gov **`https://app.ddog-gov.com`**, US1 commercial **`https://app.datadoghq.com`**. |

**Deep links:**

- Trace: `[trace <id>](DD_APP_BASE/apm/trace/<trace_id>)` ([Trace view](https://docs.datadoghq.com/tracing/trace_explorer/trace_view/))
- Synthetic test: `[<name>](DD_APP_BASE/synthetics/details/<public_id>)`
- Synthetic result: `[result <result_id>](DD_APP_BASE/synthetics/details/<public_id>/result/<result_id>)`
- Monitor: `[<title>](DD_APP_BASE/monitors/<id>)`
- Event explorer: `[events <window>](DD_APP_BASE/event/explorer?from=<from_ts_ms>&to=<to_ts_ms>)`
- K8s Pods Overview: `[K8s Pods – <cluster>](DD_APP_BASE/orchestration/overview/pod?pc=kube_cluster%3A<cluster>)` — scope to the affected cluster; omit `pc=` to show all clusters
## Monitored tests (filter list)
**Test type:** Include only **browser** synthetics (`type == "browser"` in `tests[]`). **Ignore** API, mobile, and any other `type` — do not fetch results or mention them in the report.

**Enabled state:** Include only tests that are **enabled / actively monitoring**. In the list-tests response this is typically `active: true`. **Ignore** paused, disabled, or inactive tests (`active: false` or equivalent) — do not pull results for them.

Only report on tests that pass **both** filters above **and** whose name slug matches one of these keywords. 
```
home
financial_reporting
integrated_risk
operational_reporting
xbrl_financial_reporting
```
To match: `re.sub(r'[^a-z0-9]+', '_', name.lower())` — check if any keyword is a substring of the slug.

## Step 1 — Fetch all tests
```
GET https://api.ddog-gov.com/api/v1/synthetics/tests
```
Parse `tests[]`: keep `public_id`, `name`, `type` for each candidate. **Filter** to tests where `type == "browser"`, `active` is true (enabled), **and** the name matches the keyword slug rules above. Drop everything else before doing any results requests.

## Step 2 — Pull failed results for the date window

> **Gov endpoint caveat:** `from_ts` is **silently ignored** on `api.ddog-gov.com` as a filter. `to_ts` is **not** ignored — it anchors where pagination begins (results older than `to_ts` are returned). Use this to skip ahead to the target window rather than paging from the most recent results.

For each **browser** test remaining after Step 1 filters, **always seed the first call with `to_ts = WIN_END_MS + 1`** to start paging from near the window end rather than from today. Omitting `to_ts` forces paging through weeks of recent data before reaching the target window (e.g. 90+ pages for a 6-week-old incident).

Use only the browser results endpoint (API and other synthetic types are out of scope):

`GET /api/v1/synthetics/tests/browser/{public_id}/results?to_ts=<WIN_END_MS + 1>`

Each response returns up to **150 results** (most recent first, relative to `to_ts`) and a `last_timestamp_fetched` cursor.

**Paginating backwards:** use `to_ts=<last_timestamp_fetched - 1>` from each response as the query param for the next call. Repeat until `last_timestamp_fetched < WIN_START_MS` or `results` is empty.

> **Unit note:** `last_timestamp_fetched` is in **milliseconds** (e.g. `1775689691856`). Pass it directly as `to_ts`; do not divide by 1000.

```
# First call — start from near window end
GET /api/v1/synthetics/tests/browser/{public_id}/results?to_ts=<WIN_END_MS + 1>

# Subsequent calls — walk backwards using cursor
GET /api/v1/synthetics/tests/browser/{public_id}/results?to_ts=<last_timestamp_fetched - 1>
```

A run is **failed** when:
- `result.passed == false`, OR
- top-level `status == 1`, OR
- `result.errorCount > 0`, OR
- `result.stepCountCompleted < result.stepCountTotal` (browser)

Collect `errorMessage`, `check_time`, `probe_dc`, `result_id`, `public_id`, `name` for every failed run.

## Step 3 — Cluster by root cause
Normalize `errorMessage` into buckets using [error-buckets.md](./references/error-buckets.md).
Count runs per bucket. Most common bucket = **primary root cause**. Buckets that only affect 1 test = **outlier**.

## Step 4 — Identify impacted services and teams
### 4a — Map test name → service keywords
Extract service keywords from the failing test name slug, then look up the service and owner in [test-service-map.md](./references/test-service-map.md).

### 4b — Report impacted services
In the mandatory report, add an **Impacted services** section listing:
- The service names linked to the failing test(s)
- Their criticality from `wk.cat.criticality` tags or labels
- The owning team(s) with contact info from `wk.cat.maintainer` tags or labels.

## Step 5 — Automated follow-up investigation
After producing the mandatory report, **always execute these steps automatically** without waiting for the user to ask.

### 5a — Confirm cross-environment isolation
Using the Step 2 results already collected, tally failed run counts by environment prefix:
| Env prefix (from test name) | Failed runs |
|---|---|
| Prod (us-gov) | N |
| Prod-EU | N |
| Prod-Apac | N |
| Demo | N |
| Sandbox | N |
State clearly whether the outage was env-isolated or global. A Prod-only burst strongly implies a `us-gov-west-1` gateway or login-page incident rather than a product regression.

### 5b — Query Datadog Events for signals before failure onset
Fetch events from 2 hours before the first failure through the failure onset. Use **seconds** for `start`/`end`. The API returns at most 1000 events per call, so keep windows narrow (≤2h).
```
GET https://api.ddog-gov.com/api/v1/events?start=<2h_before_unix_sec>&end=<first_failure_unix_sec>&tags=env:prod
```
> **Note:** `sources=deploy,source_control` reliably returns 0 on the gov endpoint — always use the broad query above and filter in post-processing.
From the returned events, **discard** events where `source` is `Kubernetes` or `Containerd` (pod lifecycle noise). The `source` field is a **plain string** in the API response — check `e.get("source") not in ("Kubernetes", "Containerd")`, not a nested `source_type_name` key. The remaining events are actionable signals. Look for:
- `src=Monitor Alert` with `alert_type=error` — monitors that were already firing before the outage
- `src=Watchdog` — anomaly detections
- Any autoscale or resource-pressure monitors on login-path services (`content-management-service`, `iam-service`, `endpoints-gateway`)
- `src=Change Tracking` events with pod-level signals (`BackOff`, `CrashLoopBackOff`, `OOMKilled`) — extract the `kube_cluster` tag and link to the K8s Pods Overview: `[K8s Pods – <cluster>](DD_APP_BASE/orchestration/overview/pod?pc=kube_cluster%3A<cluster>)`
Present these as "**Pre-outage signals**" sorted ascending by `date_happened`.

### 5c — Query Datadog Events for triggered monitor alerts during outage
Run two queries for the first ~70 minutes of the outage (narrow windows avoid hitting the 1000-event cap):
**First 37 minutes** (burst window):
```
GET https://api.ddog-gov.com/api/v1/events?start=<first_failure_unix_sec>&end=<first_failure+37min_unix_sec>&tags=env:prod
```
**Next hour** (recovery window):
```
GET https://api.ddog-gov.com/api/v1/events?start=<first_failure+37min_unix_sec>&end=<first_failure+90min_unix_sec>&tags=env:prod
```
For each query, discard `source=Kubernetes` / `source=Containerd` events. From the rest:
- `src=Monitor Alert`, `alert_type=error` → monitors triggered by the incident
- `src=Monitor Alert`, `alert_type=success` → recovery markers (useful for establishing when the incident resolved)
- `src=Watchdog`, `alert_type=error` → Datadog anomaly cascade — typically fires 30–60 min after incident onset; the `title` names the services impacted and is a reliable cross-service impact list
- `src=Change Tracking` with pod-level signals (`BackOff`, `CrashLoopBackOff`, `OOMKilled`, high CPU) → extract `kube_cluster` tag and add a K8s Pods Overview link: `[K8s Pods – <cluster>](DD_APP_BASE/orchestration/overview/pod?pc=kube_cluster%3A<cluster>)`
> **Known pattern:** `sources=monitor_alert` on the gov endpoint returns 0 events — always omit the `sources` filter and filter client-side.
List signals in ascending time order. A cluster of `error`-type Monitor Alert events on `iam-service`, `endpoints-gateway`, or login-path services at or after synthetics failure onset confirms a real platform incident (not flaky synthetics).
### 5d — Report automated findings
Append the **Automated investigation** section using the template in [report-template.md](./references/report-template.md).

### 5e — Look up deployment information
For each impacted service, attempt to identify what version was running at failure onset and whether a recent deploy was causal.

**Two deploy types require different approaches:**

#### K8s backend services
Use `kube_deployment` tag to find `Pulling` / `Pulled` / `Created` container events:
```
GET /api/v1/events?start=<7-14d_before_unix>&end=<failure_unix>&tags=kube_deployment:<service>,env:<env>&unaggregated=true
```
- Set the window to **7–14 days** before failure onset to capture the most recent rollout.
- Filter events whose `title` or `text` contains `Pulling`, `Pulled`, `Created container`, or `Started`.
- Extract version/image from tags: `image_tag:`, `image_name:`, `version:`.
- If the window returns 1000 events (capped), narrow to `env:prod-apac` or a shorter window and retry.
- Report: **`{image_name}:{image_tag} · first seen ~<ISO8601Z>`** from the earliest matching event.

> **Gotcha:** `tags=event_type:deployment` only captures **Lambda** updates, not K8s app rollouts. Lambda events have source `Amazon Lambda`; K8s rollout events have source `Kubernetes` or `Containerd` (which are normally filtered as noise — re-enable them here for deploy lookup only). Use `kube_deployment` tag filter instead.

#### CDN / frontend modules (e.g. `xbrl-module`)
Frontend modules deployed via CDN pipeline have **no Datadog Events visibility** — no `kube_deployment`, no `event_type:deployment`. Use GitHub and rmconsole instead:
1. Search GitHub for version tags near the failure time: `mcp_github_list_tags` on the repo, then `mcp_github_get_commit` on candidate SHAs to check the committer date.
2. Check what PRs were merged to trigger the release: `mcp_github_search_pull_requests` with `repo:<org>/<repo> merged:<date>`.
3. Optionally confirm via rmconsole: `mcp_rmconsole_rmconsole_list_releases` or `mcp_rmconsole_rmconsole_get_release_summaries`.

> **Known monitoring gap:** If no deploy is found in DD Events for a frontend service, note "CDN-deployed — no DD deploy observability" in the report rather than concluding no deploy occurred.

**Table cell format:** `{repo}:{tag} · first ~<ISO8601Z>` or `N/A` (no mapping, empty window, CDN — never guess).
Mirror the version/deploy in **Key findings** or **Root cause** when it drives the story.

## Mandatory report

See [report-template.md](./references/report-template.md) for the full report template.

## Notes
- **Scope:** Never include API/mobile/other synthetic types or disabled/paused tests in counts, clusters, or the report—even if the user asks broadly about “synthetics.”
- **Rate limits:** if 429, back off 60 s before retrying.
- **Redaction:** Do not include PAT values, raw user IDs, or customer data in the report.
- See [error-buckets.md](./references/error-buckets.md) for triage heuristics (platform incident vs. test definition issue).
