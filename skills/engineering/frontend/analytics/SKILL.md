---
name: analytics
description: >
  Use whenever work involves product analytics, Amplitude, tracking plans,
  analytics events or properties, instrumentation, dashboards, metrics, GSM,
  ANALYTICS-PLAN.md, usage data, COE analytics review, interpreting analytics
  results, adding analytics while building a feature, reviewing event names,
  or deciding what to measure - even if the user does not say "Amplitude".
metadata:
  owner: FEDX
  version: "3.0.0"
---

# Analytics

This skill only routes. Pick the first row below whose condition is true, read that file, and follow it. Do not answer from this file and do not skip to a sub-skill without checking the table.

## Route

| If... | Read |
|---|---|
| An `ANALYTICS-PLAN.md` exists for this feature and the work is instrumenting, coding, or wiring the events it calls for | `skills/analytics-implementation/SKILL.md` — it will send you to `skills/add-analytics/SKILL.md` for the SDK call patterns |
| No `ANALYTICS-PLAN.md` exists, there is a TypeScript or Dart project on the Workiva analytics package to edit, and the user names a concrete change to make in it: the SDK, a provider, feature flags, global properties, or specific events/properties to emit | `skills/add-analytics/SKILL.md` |
| The work is deciding what to track, or drafting or reviewing GSM, success metrics, or an `ANALYTICS-PLAN.md` — there is no specific event to wire into code yet | `skills/analytics-planning/SKILL.md` |
| The work is interpreting dashboards, charts, live results, whether events are firing, or what the data means | `skills/analytics-analysis/SKILL.md` |
| None of the above — event or property naming questions, analytics PR review, SDK security configuration, data deletion, governance | `references/playbook/agents.md`, which routes within the playbook |

"Add tracking for X with properties Y" in a codebase is instrumentation (row 2), not planning, even when Y looks unsafe: `add-analytics` applies the data-collection check and refuses or substitutes properties itself. Multi-phase tasks route in this order: plan → implement → analyze. Hand off by reading the target file; do not recreate its rules here.

## Notes

- Every property in every route must pass `references/playbook/data-collection-guidelines.md`. It is the single, complete list; nothing else restates it.
- `analytics-planning` and `analytics-analysis` are drafts pending COE review. Say so when presenting their output as a standard.
