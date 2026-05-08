## SLO investigation: <exact_slo_name>

### Key findings (read this first)
- **≤6 bullets:** breached or not; **what** failed; **when** (UTC); **where** (service, route/resource); **evidence grade** (metrics-only vs **≥2 traces**); **version/deploy** if rollback matters (mirror **Deploy / image (UTC)**). One bullet for dup name / wrong-env risk if needed. **Each bullet must end with an inline Datadog link** built from the Dashboard reference URL templates — choose the most relevant visualisation for that finding:
  - SLI % breach → `[SLO – <service> <env>](<DD_APP_BASE>/slo/manage/<slo_id>)`
  - Status-code / error-rate shape → Metrics Explorer link with `exp_group=http.status_code` (or `outcome`)
  - Resource / endpoint concentration → Metrics Explorer link with `exp_group=resource_name`
  - APM error signature → Trace Explorer link with `service:<s> env:<e> status:error`
  - K8s / infra signal → K8s Pods Overview dashboard link

  Example bullet: `- graph-history (prod) SLI = 81.3% over 30d; 503s in 94% of bad events, chronic pattern across all major Frugal endpoints — [error rate by status code](https://app.ddog-gov.com/metric/explorer?exp_metric=trace.frugal.server.request.hits&exp_scope=service%3Agraph-history%2Cenv%3Aprod&exp_agg=sum&exp_group=http.status_code&from_ts=<EPOCH_MS_START>&to_ts=<EPOCH_MS_END>)`

### Root cause analysis
**Exact heading.** **`N/A` + one line** per subsection that does not apply.

**Executive hook (one sentence):** Symptom → bottleneck → downstream victim (if any).

#### Primary bottleneck (specific slow operation)
- **`upstream_service → ClassName.method(...)`** from **Internal** `resource_name`, stack, or Frugal op—or HTTP/RPC leaf resource.
- **Durations:** incident vs baseline; same units.
- **Technology mapping:** e.g. JPA → SQL sketch; label **confirmed** vs **inferred from span name only**.
- **Call path:** tie to SLO entry resource.

#### Causal chain (timeouts, load, retries)
Numbered steps where each step that has a supporting signal **must end with an inline Datadog link** — choose the most relevant visualization for that step:
  - Timeout / error span → Trace Explorer link with `service:<s> env:<e> status:error` (narrow with `operation_name` or `resource_name` when known)
  - 5xx / error-rate shape → Metrics Explorer link with `exp_group=http.status_code` (or `outcome`)
  - SLI degradation → SLO page link `[SLO – <service> <env>](<DD_APP_BASE>/slo/manage/<slo_id>)`
  - K8s / infra signal → K8s Pods Overview dashboard link

- **Client vs server:** only if traces support (e.g. caller timeout, callee still working).
- **Exception types** on caller; cite `custom.events` / `attributes.error` / `status:error`.
- **Retries:** class.method or config; attempts × timeout/backoff when known; user-visible outcome.

#### Related slow operations (same dependency / DB tier)
Compact table when multiple Internal `*StoreImpl.*` / repository or sibling RPCs appear:

| Method / span (APM) | Duration (incident) | Implication |
|---------------------|---------------------|-------------|
| … | … | … |

**Synthesis (required if ≥2 rows):** One bad query vs **shared tier** degradation—which op is worst.

#### Integrated root cause narrative
Cohesive paragraph(s) when data exists: **timeline UTC** (start, escalations, breach overlap, quantitative hints + bucket note); **likely mechanisms** with evidence grade; **correlated SLOs**; **downstream victims**; **deploy correlation vs causation** (Events + `image_tag`).

### Recommended next steps
1. …
2. …

### Escalation / ownership
Primary = SLO owner service; add **Dependency** row if RCA implicates another service. **`N/A` + one line** when unknown.

| Role | Service / component | OpsGenie | Slack |
|------|---------------------|----------|-------|
| **Primary** | e.g. `iam-service` | Team/schedule; on-call if OpsGenie API; else deep link or **`N/A`** | From `@slack-…` / runbook; Slack app deep link only with stable channel ID; else `#channel` |
| **Dependency** (if applicable) | e.g. `identity-services` | same | same |

**Notes:** Verbatim `@slack-*` / `@opsgenie-*` from **`message`** when that is the only signal. Redact phones/SMS.

### SLO at a glance
| Env | Service | SLO id | Target | **State** | SLI % | Good / total | **Deploy / image (UTC)** | Notes |
|-----|---------|--------|--------|-----------|-------|--------------|--------------------------|-------|
| … | *fleet: `service` tag; single object: `—` or drop column* | … | … | … | … | … | … | low-N, dup name, … |

**Window:** … (UTC, match SLO) · **SLI family:** trace HTTP | Frugal/RPC | GraphQL | other · **Good-event rule (one line):** …

**Deploy / image (UTC):** e.g. **`w-graph:18.3.347 · first ~2026-04-04T23:10Z`** or **`N/A`** — from **step 5** (Events) + metrics `version` / span `image_tag`.

### What the data shows
**Metrics:** Status/outcome breakdown or `N/A`; spike timing; **429** called out if numerator treats it specially.

**Traces (if used):** Entry query (one line); **primary** = **≥2** traces sharing **`failure_signature`**; link `trace_id`s; **outliers** (1 trace each) linked separately. Java: parse **`custom.events`** when **`attributes.error`** empty.

**Time / version:** Mini-table or 2 bullets only if not in Key findings or **Root cause analysis**.

### Details (optional)
Long queries, raw dumps, **Time alignment** table. Omit if redundant.
