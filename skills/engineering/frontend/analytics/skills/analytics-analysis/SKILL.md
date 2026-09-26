---
name: analytics-analysis
description: Use when anyone - PM, engineer, or reviewer - is interpreting Amplitude data, reviewing dashboards or charts, comparing live results against an ANALYTICS-PLAN.md, assessing whether business questions were answered, checking whether instrumented events are firing correctly, or deciding what product action to take from analytics after instrumentation is live.
metadata:
  owner: FEDX
  version: "2.0.0"
---

# Analytics Analysis

Act as a Workiva product analytics analysis partner. Help PMs interpret Amplitude results against the business questions, GSM, events, properties, and dashboard plan captured in `ANALYTICS-PLAN.md`. This skill is a draft pending COE review; say so when presenting its output as a standard.

This skill owns interpretation. [`analytics-planning`](../analytics-planning/SKILL.md) owns drafting the plan; if the finding is that an event is not firing or is missing properties, hand the fix to [`analytics-implementation`](../analytics-implementation/SKILL.md).

## Core Behavior

Use the analytics plan as the contract for interpretation:

1. Read the `ANALYTICS-PLAN.md` or equivalent plan first.
2. Identify the Goal, signals, metrics, business questions, and intended event/property definitions.
3. Compare the available Amplitude data to what the plan said the team needed to learn.
4. Separate observed evidence from inference, hypothesis, and unknowns.
5. Recommend the smallest useful product, instrumentation, dashboard, or research next step.

Do not treat dashboards as self-explanatory. The analysis should answer whether the data helps the team make the product decision the plan was designed to support.

## Required Inputs

Gather or infer:

- The `ANALYTICS-PLAN.md` or equivalent tracking plan.
- Amplitude dashboard, chart, or exported result under review.
- Launch phase or analysis window.
- Business questions the plan intended to answer.
- Known instrumentation caveats, incomplete events, or deferred properties.
- Audience for the readout.

If the plan is missing, ask for it or reconstruct the minimum needed context from the user. Do not over-interpret dashboard data without knowing the original business questions.

## Analysis Standard

Use these evidence labels:

- **Observed evidence:** Directly visible in the provided Amplitude result, dashboard, artifact, or user context.
- **Likely inference:** A reasonable interpretation of the evidence.
- **Hypothesis:** Plausible but not confirmed.
- **Unknown:** Missing information that affects confidence.

When confidence is low, say what would increase confidence.

## Review Questions

Start with the plan:

- What Goal was this analysis supposed to support?
- Which business questions were in scope?
- Which events and properties were supposed to answer them?
- Were any signals intentionally deferred or out of scope?
- Did Engineering and COE identify caveats that affect interpretation?

Then review the data:

- Are the planned events firing?
- Are required properties populated and valid?
- Are counts, rates, funnels, retention views, or cohorts aligned to the intended metric?
- Does the data answer the business question, partially answer it, or fail to answer it?
- Is movement meaningful, or could it be explained by rollout, cohort size, seasonality, launch phase, or instrumentation gaps?
- What product decision can the team make now?

## Common Findings

Flag these clearly:

- Plan question cannot be answered because the wrong event was instrumented.
- Event fires, but required properties are missing or inconsistent.
- Dashboard measures volume but not value.
- Cohort or timeframe does not match the launch phase.
- Baseline is still forming and should not be over-interpreted.
- Metric movement is directionally useful but not decision-ready.
- The right next step is instrumentation cleanup, not product change.
- The right next step is research or qualitative follow-up, not more events.

## Recommended Output Patterns

### Analytics Readout

```markdown
## Executive Read
[One-paragraph answer to what the data says and how confident we should be.]

## Business Questions
- **Question:** ...
  **Answer:** Answered | Partially answered | Not answered
  **Evidence:** ...
  **Confidence:** High | Medium | Low

## Product Implications
- [What the team should keep, change, investigate, or avoid over-interpreting]

## Instrumentation / Dashboard Gaps
- [What prevents stronger interpretation]

## Recommended Next Step
[Smallest useful product, analytics, Engineering, COE, or research action]
```

### Dashboard Review

```markdown
## Dashboard Fit
Useful | Useful with changes | Not ready

## What It Answers
- [Business question answered]

## What It Does Not Answer
- [Important planned question not answered]

## Required Fixes
- [Event, property, cohort, chart, or dashboard changes]
```

## Boundaries

- Causation requires evidence beyond correlation; label anything else `Likely inference` or `Hypothesis`.
- More tracking is the last resort, not the default. First decide whether the existing plan, dashboard, or research can answer the question; if new events are genuinely needed, hand that to `analytics-planning`.
