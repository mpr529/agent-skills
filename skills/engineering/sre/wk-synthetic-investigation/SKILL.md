---
name: wk-synthetic-investigation
description: >-
  Investigates Datadog Synthetics **browser** test failures only (ignore API, mobile, and other types).
  Considers **enabled** tests only (ignore paused/disabled synthetics). Fetches failed runs
  for a given date window via REST, clusters error messages into root-cause groups and produces a BLUF report
  with root cause first, next steps, and team contacts with Slack links.
  Use when a user asks why synthetic checks failed or to generate a synthetics failure report for a date range.
---

# Synthetics Failure Investigation

Investigate browser synthetic test failures using the Datadog MCP tools. Produce a report that is concise, evidence-backed, and structured with clear section headers so it can be split across Slack messages.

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

5. **Link every claim.** Every factual claim in the report must include an inline Datadog link so the reader can verify the finding in one click. This is non-negotiable — a report section without at least one inline link is incomplete. When you reference a synthetic test, link to its detail page. When you cite a monitor alert, link to the monitor. When you name a service, link to the relevant dashboard or APM view. When you suggest investigating K8s pods, link to K8s Pods Overview scoped to the cluster. See [dashboard-links.md](references/dashboard-links.md) for URL templates.

6. **Never invent data.** When data is unavailable (rate limits, permissions, no spans, MCP gaps), state what's missing and why. Surface it as an unknown, don't fill in blanks.

7. **All times in UTC.**

8. **No horizontal rules.** Never use `---` in the report output. These do not render correctly in Slack. Use section headers (`###`) to separate sections instead.

9. **Link systems and teams to the Software Catalog.** When mentioning a system or owning team by name, hyperlink it to its Software Catalog page using the `wk.cat.system` or `wk.cat.maintainer` tag. If these tags are not present on the service's metrics or traces, do not guess the slug — render the name as plain text and note the missing catalog tag in the Unknowns section. See [dashboard-links.md](references/dashboard-links.md) for URL templates.

## Redaction

No API keys, tokens, or PII in output. Test IDs, service names, error messages, and deployment tags are fine. Slack channel handles are fine; private on-call details beyond what OpsGenie would show a teammate are not.

## References

- [Report example](references/report-example.md) — a realistic example showing the target style and density
- [Dashboard link templates](references/dashboard-links.md) — URL patterns for inline Datadog links
- [Test → service map](references/test-service-map.md) — maps test name patterns to backing services and owner teams
