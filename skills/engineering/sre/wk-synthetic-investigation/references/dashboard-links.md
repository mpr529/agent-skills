# Dashboard link templates

Fill all `<…>` placeholders before rendering. Always render as a named markdown link: `[Label](<filled URL>)`.

## Base URL

| Datadog Org | Base URL |
|-------------|----------|
| Gov | `https://app.ddog-gov.com` |
| Commercial | `https://app.datadoghq.com` |

Determine which org the target cluster belongs to from the Datadog MCP server instructions (the `RULE:` block lists clusters per org). Use the matching base URL for all dashboard links.

## Templates

### Synthetic test

```
<BASE_URL>/synthetics/details/<PUBLIC_ID>
```

### Synthetic result

```
<BASE_URL>/synthetics/details/<PUBLIC_ID>/result/<RESULT_ID>
```

### PSRE Wdesk Availability dashboard

```
<BASE_URL>/dashboard/rzw-fwr-swe/psre-wdesk-availability-synthetic-dashboard
```

### Monitor

```
<BASE_URL>/monitors/<MONITOR_ID>
```

### Event explorer

```
<BASE_URL>/event/explorer?from=<EPOCH_MS_START>&to=<EPOCH_MS_END>
```

### K8s Pods Overview

```
<BASE_URL>/orchestration/overview/pod?pc=kube_cluster%3A<CLUSTER>
```

Scope to the affected cluster. Omit `pc=` to show all clusters.

### APM service map

```
<BASE_URL>/apm/map
```

### Synthetics test list

```
<BASE_URL>/synthetics/tests
```
