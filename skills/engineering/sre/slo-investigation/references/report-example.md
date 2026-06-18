# Report example

This is an example of a good investigation report. Match this style and density — concise, evidence-backed, structured with clear headers. Every section must contain inline Datadog links so the reader can verify claims in one click. This is not a template to fill in; adapt the structure to what the investigation actually finds.

**Formatting rules:** Do not use `---` horizontal rules — they break in Slack. Use `###` headers to separate sections.

## SLO investigation: [graph-history](https://h.plat.workiva.net/s/catalog/catalog/default/system/graph-history) availability (prod)

### Severity

SLI at **81.3%** against a 99.5% target over 30d — **breached**, ongoing. ~18,700 bad events out of ~100,000 total. This is real: denominator volume is high and the pattern is sustained, not a single spike. ([SLO page](https://app.ddog-gov.com/slo/manage/abc123def456))

### Root cause

503s account for 94% of bad events, concentrated on two Frugal endpoints: `getCommitLogV2` (72%) and `getDocumentHistory` (22%). The pattern is chronic — not tied to a single deploy. ([Error rate by status code](https://app.ddog-gov.com/metric/explorer?exp_metric=trace.frugal.server.request.hits&exp_scope=service%3Agraph-history%2Cenv%3Aprod%2Chttp.status_code%3A2*&exp_agg=sum&exp_group=resource_name,http.status_code&from_ts=1711929600000&to_ts=1714521600000&exp_metric_1=trace.frugal.server.request.hits&exp_scope_1=service%3Agraph-history%2Cenv%3Aprod%2Chttp.status_code%3A5*&exp_agg_1=sum&exp_group_1=resource_name,http.status_code))

Traces show a consistent failure signature across 4 sampled traces: `CommitLogStoreImpl.fetchRange()` times out after ~30s, causing the Frugal server handler to return 503. The store method maps to a JPA repository call (inferred from span name — SQL shape not confirmed). Multiple repository spans are elevated in the same traces, suggesting shared database tier pressure rather than one bad query. ([Error traces – graph-history](https://app.ddog-gov.com/apm/traces?query=service%3Agraph-history%20env%3Aprod%20status%3Aerror&from_ts=1711929600000&to_ts=1714521600000))

Deploy `w-graph:18.3.347` rolled out ~2026-04-04T23:10Z. Error rate did not step-change at deploy time — the degradation predates it by ~5 days. Correlation with deploy is weak. ([Deploy events](https://app.ddog-gov.com/event/explorer?from=1711929600000&to=1714521600000))

### Next steps

1. Investigate database tier health for the graph-history backing store — look for slow query logs, connection pool saturation, or lock contention ([K8s Pods – prod](https://app.ddog-gov.com/dashboard/4za-cip-mbv/kubernetes-pods-overview-per-team?tpl_var_cluster[0]=prod&tpl_var_wk.cat.system[0]=graph-history&from_ts=1711929600&to_ts=1714521600))
2. Profile `CommitLogStoreImpl.fetchRange()` — confirm SQL shape and check for missing indexes on the commit log table
3. Consider a short-term circuit breaker or timeout reduction on the Frugal endpoints to limit 503 blast radius

### Escalation

| Role | Service | OpsGenie | Slack |
|------|---------|----------|-------|
| **Primary** | [graph-history](https://h.plat.workiva.net/s/catalog/catalog/default/system/graph-history) | @opsgenie-graph-history-oncall | #graph-history-alerts |
| **Dependency** | shared-postgres (suspected) | N/A — confirm owner | N/A — confirm owner |

### Unknowns

- Database tier metrics not checked — need to confirm whether this is connection pool, slow queries, or infrastructure pressure
- `getDocumentHistory` may have a different root cause than `getCommitLogV2` — only 2 traces sampled for that endpoint, coincidence rule not fully met
- No OpsGenie schedule found for the shared-postgres dependency — escalation contact needs manual confirmation
- Memory and CPU usage not checked; no K8s pressure signals investigated yet
