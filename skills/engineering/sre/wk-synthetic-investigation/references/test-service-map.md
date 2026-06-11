# Test name → service and owner map

When identifying impacted services from failing browser tests, use this map as a starting point. Match test names by extracting recognizable keywords — exact slug matching is not required.

For tests not covered here, extract nouns from the test name and search the service catalog via Datadog MCP tools or `wk.cat.maintainer` / `service` tags.

## Known mappings

| Test name pattern | Backing services | Primary owner teams |
|---|---|---|
| `xbrl` / `xbrl financial reporting` | `xbrl-orchestrator`, `xbrl-data-server`, `xbrl-translator`, `xbrl2-validation-agent`, `xbrl-importer` | **sgf**, **speed** |
| `financial reporting` (non-XBRL) | `financial-reporting`, `wdesk` | look up in catalog |
| `integrated risk` | `integrated-risk` | look up in catalog |
| `operational reporting` | `operational-reporting` | look up in catalog |
| `home` / login flow | `content-management-service`, `frontend-shell` | **account-security**, **frontend-shell** |
