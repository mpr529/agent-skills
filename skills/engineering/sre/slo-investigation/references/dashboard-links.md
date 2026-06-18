# Dashboard link templates

Fill all `<…>` placeholders before rendering. Always render as a named markdown link: `[Dashboard name – identifier](<filled URL>)`.

## Base URL

| Datadog Org | Base URL |
|-------------|----------|
| Gov | `https://app.ddog-gov.com` |
| Commercial | `https://app.datadoghq.com` |

Determine which org the target cluster belongs to from the Datadog MCP server instructions (the `RULE:` block lists clusters per org). Use the matching base URL for all dashboard links.

## Time units

| Dashboard | `from_ts` / `to_ts` unit |
|-----------|--------------------------|
| K8s Pods Overview | epoch **seconds** |
| Metrics Explorer | epoch **milliseconds** (seconds × 1000) |
| Trace Explorer | epoch **milliseconds** (seconds × 1000) |

Derive time windows from the SLO history response — do not use current time.

## Templates

### SLO page

```
<BASE_URL>/slo/manage/<SLO_ID>
```

### K8s Pods Overview

```
<BASE_URL>/dashboard/4za-cip-mbv/kubernetes-pods-overview-per-team?fromUser=false&refresh_mode=sliding&tpl_var_team[0]=<TEAM_NAME>&tpl_var_cluster[0]=<ENVIRONMENT>&tpl_var_wk.cat.system[0]=<SYSTEM_NAME>&from_ts=<EPOCH_START>&to_ts=<EPOCH_END>
```

| Placeholder | Source |
|-------------|--------|
| `TEAM_NAME` | `wk.cat.maintainer` or `team` tag; fall back to `service` tag and note the substitution |
| `ENVIRONMENT` | `env` tag |
| `SYSTEM_NAME` | `wk.cat.system` tag |

### Metrics Explorer — error rate (two expressions)

```
<BASE_URL>/metric/explorer?exp_metric=<HITS_METRIC>&exp_scope=<SCOPE>,<SUCCESS_FILTER>&exp_agg=sum&exp_group=resource_name,http.status_code&from_ts=<EPOCH_MS_START>&to_ts=<EPOCH_MS_END>&exp_metric_1=<HITS_METRIC>&exp_scope_1=<SCOPE>,<FAILURE_FILTER>&exp_agg_1=sum&exp_group_1=resource_name,http.status_code
```

| Placeholder | Source |
|-------------|--------|
| `HITS_METRIC` | Bare metric name from SLO query — strip `count:` / `sum:` prefix (e.g. `count:trace.frugal.server.request.hits` → `trace.frugal.server.request.hits`) |
| `SCOPE` | SLO tag filters without status filter (e.g. `service:graph-history,env:prod`) |
| `SUCCESS_FILTER` | From SLO numerator condition (e.g. `http.status_code:2*` for HTTP, `outcome:success` for GraphQL) |
| `FAILURE_FILTER` | Bad-event complement (e.g. `http.status_code:5*`, or `http.status_code:429` when excluded from good events) |

For GraphQL, swap `http.status_code` for `outcome` in `exp_group` and scope filters.

### Metrics Explorer — resource concentration

```
<BASE_URL>/metric/explorer?exp_metric=<HITS_METRIC>&exp_scope=<SCOPE>&exp_agg=sum&exp_group=resource_name&from_ts=<EPOCH_MS_START>&to_ts=<EPOCH_MS_END>
```

Same placeholders as error rate; only `exp_group` changes. Include when one resource drives ≥50% of errors.

### Trace Explorer

```
<BASE_URL>/apm/traces?query=service%3A<SERVICE>%20env%3A<ENV>%20status%3Aerror&from_ts=<EPOCH_MS_START>&to_ts=<EPOCH_MS_END>
```

Narrow with `resource_name:<OP>` or `@error.message:<text>` when the concentration is known. For HTTP SLOs, add `operation_name:http.server.request` to surface server entry spans.

## Software Catalog

When mentioning a system or a team, always hyperlink the name to the Software Catalog.

### System page

```
https://h.plat.workiva.net/s/catalog/catalog/default/system/<WK_CAT_SYSTEM>
```

| Placeholder | Source |
|-------------|--------|
| `WK_CAT_SYSTEM` | `wk.cat.system` tag on the service |

### Team page

```
https://h.plat.workiva.net/s/catalog/catalog/default/group/<WK_CAT_MAINTAINER>
```

| Placeholder | Source |
|-------------|--------|
| `WK_CAT_MAINTAINER` | `wk.cat.maintainer` tag on the service |
