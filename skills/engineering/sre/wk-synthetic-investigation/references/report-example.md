# Report example

This is an example of a good investigation report. Match this style and density — concise, evidence-backed, structured with clear headers. Every section must contain inline Datadog links so the reader can verify claims in one click. This is not a template to fill in; adapt the structure to what the investigation actually finds.

**Formatting rules:** Do not use `---` horizontal rules — they break in Slack. Use `###` headers to separate sections.

## Synthetics failure report: 2026-05-14 (UTC)

### Root cause

Platform incident — APAC login path degradation. 4 browser tests targeting `apac.wdesk.com` failed a combined 83 runs between 18:33–20:11 UTC, all with `Login UI element missing` or `Page load timeout` errors. No other environments were affected.

A Monitor Alert on [`iam-service`](https://h.plat.workiva.net/s/catalog/catalog/default/system/iam-service) APAC latency fired at 18:31 UTC ([IAM – APAC login latency p99](https://app.ddog-gov.com/monitors/12345678)), 2 minutes before the first synthetic failure. A Watchdog anomaly flagged [`endpoints-gateway`](https://h.plat.workiva.net/s/catalog/catalog/default/system/endpoints-gateway) elevated error rate at 18:44 UTC. The correlation between iam-service degradation and synthetic login failures is strong — the tests couldn't reach the password field because the login page was timing out upstream.

No recent deploy of `iam-service` was found in the 24h before onset ([deploy events](https://app.ddog-gov.com/event/explorer?from=1747158000000&to=1747244400000)). The `xbrl-module` is CDN-deployed with no Datadog deploy observability — GitHub tags show the last release was 3 days prior, unlikely to be causal.

### Cross-environment isolation

| Environment | Failed runs |
|-------------|-------------|
| Prod (us-gov) | 0 |
| Prod-EU | 0 |
| Prod-APAC | 83 |
| Demo | 0 |
| Sandbox | 0 |

APAC-isolated — regional infrastructure issue, not a code regression. ([Synthetics overview](https://app.ddog-gov.com/synthetics/tests))

### Failed tests

| Test | Failed runs | Top error |
|------|-------------|-----------|
| [APAC – Home login](https://app.ddog-gov.com/synthetics/details/abc-def-123) | 31 | Login UI element missing |
| [APAC – Financial Reporting](https://app.ddog-gov.com/synthetics/details/abc-def-456) | 24 | Page load timeout |
| [APAC – XBRL Financial Reporting](https://app.ddog-gov.com/synthetics/details/4gy-3ua-72d) | 19 | Login UI element missing |
| [APAC – Integrated Risk](https://app.ddog-gov.com/synthetics/details/abc-def-789) | 9 | Page load timeout |

**Window:** 2026-05-14 18:33–20:11 UTC · **Tests checked:** 12 · **Tests with failures:** 4

### Impacted services

| Service | Criticality | Owner | Slack |
|---------|-------------|-------|-------|
| [`iam-service`](https://h.plat.workiva.net/s/catalog/catalog/default/system/iam-service) | 1 | [account-security](https://h.plat.workiva.net/s/catalog/catalog/default/group/account-security) | [#account-security-alerts](https://slack.com/archives/C0EXAMPLE1) |
| [`endpoints-gateway`](https://h.plat.workiva.net/s/catalog/catalog/default/system/endpoints-gateway) | 1 | [platform-networking](https://h.plat.workiva.net/s/catalog/catalog/default/group/platform-networking) | [#plat-networking-alerts](https://slack.com/archives/C0EXAMPLE2) |
| [`content-management-service`](https://h.plat.workiva.net/s/catalog/catalog/default/system/content-management-service) | 1 | [account-security](https://h.plat.workiva.net/s/catalog/catalog/default/group/account-security) | [#account-security-alerts](https://slack.com/archives/C0EXAMPLE1) |

### Next steps

1. Investigate `iam-service` pod health on APAC around 18:30 UTC — check for OOM, restarts, or connection pool exhaustion: [K8s Pods – prod-apac](https://app.ddog-gov.com/orchestration/overview/pod?pc=kube_cluster%3Aprod-apac)
2. Review `endpoints-gateway` error rate and upstream dependencies during the window: [events 18:00–20:30 UTC](https://app.ddog-gov.com/event/explorer?from=1747244400000&to=1747253400000)
3. Confirm whether `iam-service` had a config change or cert rotation that could explain APAC-only impact
4. Verify recovery — check the [PSRE Wdesk Availability dashboard](https://app.ddog-gov.com/dashboard/rzw-fwr-swe/psre-wdesk-availability-synthetic-dashboard) for clean runs after 20:11 UTC

### Unknowns

- No deploy found for `iam-service` in the 24h pre-onset, but config/secret changes are not tracked in Datadog events — could be causal
- `xbrl-module` is CDN-deployed with no Datadog deploy observability — GitHub tags checked, last release 3 days prior
- Only 2 of 4 tests had enough failed runs to confidently attribute to login path timeout; the Integrated Risk failures (9 runs) may have a secondary cause
- OpsGenie on-call for platform-networking not confirmed — escalation contact needs manual lookup
