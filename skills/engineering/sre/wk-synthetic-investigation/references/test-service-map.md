# Test keyword → service / team map

Use the test name slug (normalized via `re.sub(r'[^a-z0-9]+', '_', name.lower())`) to identify affected services and primary owner teams.

## Known mappings

| Test keyword | Service names to search in catalog | Primary owner teams |
|---|---|---|
| `xbrl_financial_reporting` | `xbrl-orchestrator`, `xbrl-data-server`, `xbrl-translator`, `xbrl2-validation-agent`, `xbrl-importer` | **sgf**, **speed** |
| `financial_reporting` | `financial-reporting`, `wdesk` (generic) | look up in catalog |
| `integrated_risk` | `integrated-risk`, look up in catalog | look up in catalog |
| `operational_reporting` | `operational-reporting`, look up in catalog | look up in catalog |
| `home` | `content-management-service`, `frontend-shell` | **account-security**, **frontend-shell** |

For any keyword not in the table above, extract nouns from the test name and search the catalog:

```
rg -i "<noun>" data/repositories.yaml
```

Then read the matching repo's `owners:` field to identify the team.
