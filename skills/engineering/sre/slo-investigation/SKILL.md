---
name: slo-investigation
description: >-
  Investigates unhealthy Datadog SLOs to produce a structured analysis with
  root cause attribution. Covers breach assessment, failure attribution from
  metrics and APM spans, environment comparison, and escalation routing.
  Use when an SLO is breached, degrading, or flaky, for environment comparison
  of unhealthy SLOs, or for tracing dependencies affecting an SLO.
metadata:
  domain: sre
  version: "2.0"
---

# SLO Investigation

Investigate an unhealthy Datadog SLO using the Datadog MCP tools. Produce a report that is concise, evidence-backed, and structured with clear section headers so it can be split across Slack messages.

## Report goals

The report must enable the reader to:

1. **Assess severity** — is this real or noisy, is it ongoing or resolved, how many users/requests are affected
2. **Understand cause** — what broke, why, is it new or chronic, with evidence
3. **Take action** — who to escalate to (Slack + OpsGenie links), what to do next, whether a rollback is relevant
4. **Surface unknowns** — what the investigation couldn't determine, data gaps, and suggested follow-up questions

## Investigation principles

These override default assumptions. Follow them even when they feel counterintuitive.

1. **History is authoritative.** SLO `history` endpoint determines breach state — not monitor status. A burn-rate monitor can show OK while history shows breached. Trust history.

2. **Coincidence rule for traces.** Do not call a failure signature "primary" from a single trace. Require the same `error.type` / `peer.service` / exception pattern across **≥2 traces** before attributing root cause. Different signatures on the first two traces → keep sampling.

3. **Bulk triage: search first.** When investigating many SLOs, paginate through SLO search results before calling history on each. Don't fetch history per-SLO until the list is narrowed.

4. **429 vs 5xx are different stories.** When the SLO numerator treats 429s differently from 5xx, surface them separately. A rate-limiting spike is not the same failure mode as a server error burst.

5. **Workiva K8s: no CPU limits.** CPU limits are not configured. Compare CPU usage to **requests**, not limits. Don't report CPU throttling based on limits.

6. **Workiva K8s: memory request = limit.** Either metric works as the ceiling. Use requests in prose: "usage vs request (request = limit)."

7. **Link every claim.** Every factual claim in the report must include an inline Datadog link (Metrics Explorer, Trace Explorer, SLO page, or K8s dashboard) so the reader can verify the finding in one click. This is non-negotiable — a report section without at least one inline link is incomplete. When you reference an SLO, link to its SLO page. When you cite a metric value, link to Metrics Explorer with the query pre-filled. When you mention traces, link to Trace Explorer filtered to the relevant service/env/status. When you name a K8s resource concern, link to the K8s Pods Overview scoped to the cluster. See [dashboard-links.md](references/dashboard-links.md) for URL templates.

8. **Never invent data.** When data is unavailable (429, permissions, no spans, APM gap), state what's missing and why. Surface it as an unknown, don't fill in blanks.

9. **All times in UTC.**

10. **No horizontal rules.** Never use `---` in the report output. These do not render correctly in Slack. Use section headers (`###`) to separate sections instead.

11. **Link systems and teams to the Software Catalog.** When mentioning a system or owning team by name, hyperlink it to its Software Catalog page using the `wk.cat.system` or `wk.cat.maintainer` tag. If these tags are not present on the service's metrics or traces, do not guess the slug — render the name as plain text and note the missing catalog tag in the Unknowns section. See [dashboard-links.md](references/dashboard-links.md) for URL templates.

## Redaction

No API keys, tokens, or PII in output. SLO ids, trace ids, version tags, exception classes, and deployment names are fine. Slack channel handles are fine; private on-call details beyond what OpsGenie would show a teammate are not.

## References

- [Report example](references/report-example.md) — a realistic example showing the target style and density
- [Dashboard link templates](references/dashboard-links.md) — URL patterns for inline Datadog links
