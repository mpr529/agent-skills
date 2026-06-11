# Dashboard link templates

Fill all `<…>` placeholders before rendering. Always render as a named markdown link: `[Label](<filled URL>)`.

## Base URL

Use `https://app.ddog-gov.com` for Gov environments, `https://app.datadoghq.com` for commercial. Match the org being investigated.

## Templates

### Synthetic test

```
https://app.ddog-gov.com/synthetics/details/<PUBLIC_ID>
```

### Synthetic result

```
https://app.ddog-gov.com/synthetics/details/<PUBLIC_ID>/result/<RESULT_ID>
```

### PSRE Wdesk Availability dashboard

```
https://app.ddog-gov.com/dashboard/rzw-fwr-swe/psre-wdesk-availability-synthetic-dashboard
```

### Monitor

```
https://app.ddog-gov.com/monitors/<MONITOR_ID>
```

### Event explorer

```
https://app.ddog-gov.com/event/explorer?from=<EPOCH_MS_START>&to=<EPOCH_MS_END>
```

### K8s Pods Overview

```
https://app.ddog-gov.com/orchestration/overview/pod?pc=kube_cluster%3A<CLUSTER>
```

Scope to the affected cluster. Omit `pc=` to show all clusters.

### APM service map

```
https://app.ddog-gov.com/apm/map
```

### Synthetics test list

```
https://app.ddog-gov.com/synthetics/tests
```
