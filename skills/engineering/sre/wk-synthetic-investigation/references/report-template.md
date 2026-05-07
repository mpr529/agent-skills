# Report templates

## Mandatory report

```markdown
## Synthetics failure report: <date, UTC>

### Root cause
> **3-4 sentence BLUF.** State: what broke, in which environment, for how long, and whether it was a platform incident or a product/test issue. End each sentence that cites a specific signal with an inline Datadog link — choose the most relevant visualization:
> - Failing synthetic test → `[<name>](DD_APP_BASE/synthetics/details/<public_id>)`
> - Error burst / shape → `[events <window>](DD_APP_BASE/event/explorer?from=<from_ts_ms>&to=<to_ts_ms>)`
> - Monitor alert that fired → `[<monitor title>](DD_APP_BASE/monitors/<id>)`
> - Synthetics availability trend → `[PSRE Wdesk Availability](DD_APP_BASE/dashboard/rzw-fwr-swe/psre-wdesk-availability-synthetic-dashboard)`
> - K8s / pod signal (OOM, CrashLoop, high CPU) → `[K8s Pods – <cluster>](DD_APP_BASE/orchestration/overview/pod?pc=kube_cluster%3A<cluster>)`
>
> Example: "The XBRL Financial Reporting browser synthetic on `apac.wdesk.com` ([4gy-3ua-72d](DD_APP_BASE/synthetics/details/4gy-3ua-72d)) failed 59 consecutive times between 18:33–20:11 UTC with `Sub-test failed: Page does not contain given text`. A Monitor Alert on `iam-service` fired at 18:31 UTC ([IAM – APAC login latency](DD_APP_BASE/monitors/12345678)), 2 minutes before the first synthetic failure."

---

### Full analysis

#### Error detail
**Primary bucket (all runs):** <one sentence — error mechanism + where in the flow it breaks>
**Secondary / outliers:** <one line each, or "none">
**Error shape (runs):** `[..XX.X..]` where `.` = quiet period, `X` = burst (~1h buckets if hourly data available)

#### Failed tests at a glance
| Public ID | Test name | Failed runs | Top error |
|-----------|-----------|-------------|-----------|
| `<id>` | [<name>](DD_APP_BASE/synthetics/details/<public_id>) | N | <bucket> |

**Window:** <YYYY-MM-DD HH:MMZ – HH:MMZ> · **Site:** Gov / Commercial · **Tests checked:** N · **Tests with failures:** M

#### Impacted services
| Service | Criticality | Owner team | Slack | OpsGenie |
|---------|-------------|------------|-------|----------|
| `<service-name>` | 1/2/3 | team | [#channel](url) | Team Name |

#### Teams to engage
| Team | Why | Slack | OpsGenie |
|------|-----|-------|----------|
| … | … | [#channel](url) | Team Name |

#### Next steps
Each step that references a Datadog resource **must end with an inline link** — choose the most relevant:
- Specific failed test → `[<name>](DD_APP_BASE/synthetics/details/<public_id>)`
- Specific failed result → `[result <result_id>](DD_APP_BASE/synthetics/details/<public_id>/result/<result_id>)`
- Monitor to check → `[<title>](DD_APP_BASE/monitors/<id>)`
- Events window → `[events <HH:MM–HH:MM UTC>](DD_APP_BASE/event/explorer?from=<from_ts_ms>&to=<to_ts_ms>)`
- APM service map → `[APM service map](DD_APP_BASE/apm/map)`
- Synthetics test list → `[Synthetics tests](DD_APP_BASE/synthetics/tests)`
- K8s / pod signal (OOM, CrashLoop, high CPU) → `[K8s Pods – <cluster>](DD_APP_BASE/orchestration/overview/pod?pc=kube_cluster%3A<cluster>)`

1. <Actionable, owner-specific — e.g. "Check `<service>` pod health on APAC around HH:MM UTC: [APM service map](DD_APP_BASE/apm/map)">
2. <e.g. "Review deploys before HH:MM UTC on APAC: [events HH:MM–HH:MM UTC](DD_APP_BASE/event/explorer?from=<from_ts_ms>&to=<to_ts_ms>)">
3. <e.g. "If sub-test assertion stale, update selector in [Synthetics tests](DD_APP_BASE/synthetics/tests)">
4. <e.g. "Confirm whether other envs also failed: [PSRE Wdesk Availability](DD_APP_BASE/dashboard/rzw-fwr-swe/psre-wdesk-availability-synthetic-dashboard)">

### References
Clickable `[label](DD_APP_BASE/...)`.

| Kind | Link |
|------|------|
| Failing test | [<name>](DD_APP_BASE/synthetics/details/<public_id>) |
| Failed result (primary) | [result <result_id>](DD_APP_BASE/synthetics/details/<public_id>/result/<result_id>) |
| Failed result (outlier) | [result <result_id>](DD_APP_BASE/synthetics/details/<public_id>/result/<result_id>) |
| Monitor alert | [<monitor title>](DD_APP_BASE/monitors/<monitor_id>) |
| Event explorer (outage window) | [events <HH:MM–HH:MM UTC>](DD_APP_BASE/event/explorer?from=<from_ts_ms>&to=<to_ts_ms>) |
| APM service map | [APM service map](DD_APP_BASE/apm/map) |
| Synthetics availability dashboard | [PSRE Wdesk Availability](DD_APP_BASE/dashboard/rzw-fwr-swe/psre-wdesk-availability-synthetic-dashboard) |
| Synthetics list | [Synthetics tests](DD_APP_BASE/synthetics/tests) |

### Details (optional)
Raw error counts per bucket, per-test breakdown, probe_dc distribution.
```

## Automated investigation section

Append this after the mandatory report (Step 5d):

```markdown
### Automated investigation

#### Cross-environment isolation
| Env | Failed runs |
|-----|-------------|
| Prod (us-gov) | N |
| Prod-EU | N |
| Prod-APAC | N |
| Demo | N |
| Sandbox | N |

**Verdict:** <env-isolated / global> — <one-sentence implication, e.g. "Prod-APAC only → APAC cluster degradation, not a code regression or global gateway issue">

#### Pre-outage signals (2h before first failure)
| Time (UTC) | Alert type | Source | Service | Team | Link |
|------------|------------|--------|---------|------|------|
| HH:MM | error/warn | Monitor Alert | `<svc>` | team | [monitor title](DD_APP_BASE/monitors/<id>) |
| HH:MM | info | Change Tracking | `<pod>` | team | [K8s Pods – <cluster>](DD_APP_BASE/orchestration/overview/pod?pc=kube_cluster%3A<cluster>) — OOMKilled / CrashLoopBackOff / BackOff |

_No non-K8s signals found_ (if empty)

#### Monitor alerts during outage
| Time (UTC) | Alert type | Source | Service | Team | Link |
|------------|------------|--------|---------|------|------|
| HH:MM | error | Monitor Alert | `<svc>` | team | [monitor title](DD_APP_BASE/monitors/<id>) |
| HH:MM | error | Watchdog | `<svc>` | team | anomaly description |
| HH:MM | info | Change Tracking | `<pod>` | team | [K8s Pods – <cluster>](DD_APP_BASE/orchestration/overview/pod?pc=kube_cluster%3A<cluster>) — OOMKilled / CrashLoopBackOff / high CPU |

_No monitor alert events found_ (if empty)

#### Deployment information
| Service | Deploy type | Image / version | First seen (UTC) |
|---------|-------------|-----------------|-----------------|
| `<service>` | K8s / CDN / Lambda | `<repo>:<tag>` | `<ISO8601Z>` |

_Source: `GET /api/v1/events?tags=kube_deployment:<svc>,env:<env>` — filter for Pulling/Pulled/Created events and extract `image_tag:`, `version:` tags. CDN-deployed frontend modules (e.g. `xbrl-module`) have no DD observability — use GitHub tags + rmconsole._

#### Resolution
**Last failure:** HH:MM UTC · **First clean run:** HH:MM UTC (or "natural self-heal, no recorded intervention")
**Total outage duration:** ~N minutes

**Revised root cause** (if new signals change the picture): <updated 1–2 sentence summary incorporating event findings>
**Additional teams to engage** (from events): list any new teams not already in the report
```
