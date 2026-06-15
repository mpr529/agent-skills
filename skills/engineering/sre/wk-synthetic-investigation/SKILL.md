---
name: wk-synthetic-investigation
description: >-
  Investigates Datadog Synthetics **browser** test failures only (ignore API, mobile, and other types)
  via the Datadog MCP server. Considers **enabled** tests only (ignore paused/disabled synthetics).
  Fetches failed runs for a given date window, clusters error messages into root-cause groups,
  and produces a BLUF report with root cause first, next steps, and team contacts with Slack links.
  Use when a user asks why synthetic checks failed or to generate a synthetics failure report for a date range.
---

# Synthetics Failure Investigation

Investigate browser synthetic test failures using the Datadog MCP server. Produce a report that is concise, evidence-backed, and structured with clear section headers so it can be split across Slack messages.

## Datadog MCP

Use the Datadog MCP server for all data access — synthetics tests and results, events, monitors, metrics, and APM traces.

- Do **not** use the Datadog Pup CLI, curl, or direct REST calls.
- Authentication is handled by the MCP server — do not ask for Personal Access Tokens, API keys, or Application keys.
- If Datadog MCP tools are unavailable, report error and exit.

## Report goals

The report must enable the reader to:

1. **Determine root cause** — platform incident vs. test definition issue, with evidence from error clustering, cross-environment patterns, and correlated events/monitors
2. **Take action** — who to engage (Slack + OpsGenie links), concrete next steps tied to the root cause, with Datadog links
3. **Surface unknowns** — what the investigation couldn't determine, data gaps, services without deploy visibility, and suggested follow-up

## Investigation principles

These override default assumptions. Follow them even when they feel counterintuitive.

1. **Browser tests only.** Ignore API, mobile, and all other synthetic types — even if the user asks broadly about "synthetics." Investigate enabled tests only; skip paused or disabled tests.

2. **Platform incident vs. test issue.** Multiple tests failing with the same error in the same window = platform/infra incident (login path, gateway, DNS). Single test with a recurring error = test definition issue (stale selector, flaky assertion). This distinction drives who to engage and what action to recommend.

3. **Cross-environment isolation.** Always check whether failures are confined to one environment or global. An env-isolated burst (e.g. APAC-only) points to regional infrastructure, not a code regression. A global burst points to a shared dependency or a platform-wide incident.

4. **CDN deploy blind spot.** CDN-deployed frontend modules (e.g. `xbrl-module`) have no Datadog deploy observability — no `kube_deployment` tag, no deployment events. Check GitHub tags and rmconsole instead of concluding no deploy occurred. Note the gap in the report.

5. **Link every claim.** Every factual claim in the report must include an inline Datadog link so the reader can verify the finding in one click. See [dashboard-links.md](references/dashboard-links.md) for URL templates.

6. **Never invent data.** When data is unavailable (rate limits, permissions, no spans, MCP gaps), state what's missing and why. Surface it as an unknown, don't fill in blanks.

7. **All times in UTC.**

## Redaction

No secrets or PII in output. Test IDs, service names, error messages, and deployment tags are fine. Slack channel handles are fine; private on-call details beyond what OpsGenie would show a teammate are not.

## References

- [Report example](references/report-example.md) — a realistic example showing the target style and density
- [Dashboard link templates](references/dashboard-links.md) — URL patterns for inline Datadog links
- [Test → service map](references/test-service-map.md) — maps test name patterns to backing services and owner teams
