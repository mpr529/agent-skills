# Draft Examples

These examples are draft teaching material pending COE review. Do not treat them as canonical until the COE approves the format and content standard.

Use examples to calibrate quality, not as content to copy into a real tracking plan.

## Good Example Excerpts

Scenario: A fictional Workiva team is launching guided framework version review for Sustainability customers. The feature helps users identify metrics linked to outdated reporting frameworks and take corrective action.

### GSM And Business Questions

```markdown
## 2. GSM And Business Questions
**Goal:** Sustainability Managers can identify and correct outdated framework tags before reporting deadlines with less manual review.
**Primary Signal:** Users who encounter an outdated framework alert take corrective action in the same workflow.
**Primary Metric:** Percentage of users who view an outdated framework alert and complete a retagging action within the same session.
**Target / Directional Range:** Increase over the first 90 days after GA.
**Baseline Status:** Unknown - first 30 days will establish baseline.

**Supporting Signals:**
- Users inspect the source or context behind an outdated framework alert.
- Users dismiss fewer alerts as the workflow is refined.
- Users complete retagging without opening a support ticket.

**Business Questions This Plan Answers:**
1. Are users acting on outdated framework alerts when they see them?
2. Which alert contexts lead to correction versus dismissal?
3. Is the workflow creating enough confidence for users to complete retagging without support?
```

Why it is good:

- The goal is an outcome, not "ship alerts."
- The primary signal is observable behavior.
- The metric is a proxy, and the baseline maturity is honest.
- The business questions can guide event selection.

### Scope / Intentionally Not Tracked

```markdown
## 3. Scope / Intentionally Not Tracked
**In scope:**
- EAP and Beta usage of outdated framework alert review in Sustainability workspaces.
- Alert views, source/context inspection, retagging completion, dismissal, and workflow abandonment.

**Out of scope / intentionally not tracked:**
- Names of frameworks, documents, metrics, sections, or reports - these may expose customer data or customer-specific context.
- Full page-level clickstream behavior - not needed to answer the current business questions.
- Bulk retagging automation - deferred until the workflow is available.
```

Why it is good:

- The plan says no to tempting but unsafe or noisy data.
- Out-of-scope choices are explicit and defensible.

### Analytic Events

```markdown
## 3. Analytic Events
### 3A. Measurement Summary
| Bucket | Metric | Event | Property or Derivation | Business Question |
| --- | --- | --- | --- | --- |
| Track Now | Alert-to-correction rate | View Framework Version Alert + Complete Framework Retagging | Same-session sequence by `workspace_id` and `user_resource_id` | Q1 |
| Track Now | Alert dismissal rate | Dismiss Framework Version Alert | Count by `alert_type` and `initiated_from` | Q2 |
| Defer | Support-assisted correction rate | Existing support data join | Requires support taxonomy alignment | Q3 |
| Consider Removal | Hover count on alert icon | Hover Framework Version Alert | Low decision value; likely interaction noise | Q2 |
```

Why it is good:

- The summary maps events to business questions.
- It defers useful-but-not-ready analysis.
- It marks low-value interaction tracking for removal.

### Analytic Event Properties

```markdown
### 3C. Property Details
| Property | Type | On Events | Purpose | Sample Value | Phase |
| --- | --- | --- | --- | --- | --- |
| `initiated_from` | string | View Framework Version Alert, Dismiss Framework Version Alert | Identifies where the alert appeared without creating duplicate events | `metric_panel` | EAP |
| `alert_type` | string | View Framework Version Alert, Dismiss Framework Version Alert | Groups safe alert categories without sending framework or document names | `deprecated_framework` | EAP |
| `retagging_method` | string | Complete Framework Retagging | Distinguishes manual versus guided correction | `guided` | Beta |
```

Why it is good:

- Properties are safe, categorical, and decision-linked.
- The example avoids customer data and names.
- It uses a property instead of duplicating events by UI location.

## Poor Example Excerpts

Scenario: The same fictional team jumps straight to tracking every UI interaction.

### Weak GSM

```markdown
**Goal:** Launch framework alert tracking.
**Primary Signal:** Users click on the feature.
**Primary Metric:** Number of alert clicks.
```

Why it is poor:

- The goal is delivery-focused.
- The signal is activity, not success.
- The metric does not show whether users corrected outdated tags.

### Over-Tracking

```markdown
| Bucket | Metric | Event | Property or Derivation | Business Question |
| --- | --- | --- | --- | --- |
| Track Now | Alert engagement | Hover Framework Alert Icon | Event count | Q1 |
| Track Now | Alert engagement | Click Framework Alert Icon | Event count | Q1 |
| Track Now | Alert engagement | Expand Framework Alert Tooltip | Event count | Q1 |
| Track Now | Alert engagement | Collapse Framework Alert Tooltip | Event count | Q1 |
```

Why it is poor:

- The events measure UI activity rather than workflow progress.
- The events are granular enough to create noise and volume.
- The plan does not explain what decision each event supports.

### Unsafe Property

```markdown
| Property | Type | On Events | Purpose | Sample Value | Phase |
| --- | --- | --- | --- | --- | --- |
| `framework_name` | string | View Framework Version Alert | Shows which framework was involved | `Customer-specific framework name` | EAP |
| `document_title` | string | Complete Framework Retagging | Helps identify where retagging happened | `FY26 ESG Draft` | EAP |
```

Why it is poor:

- The properties may expose customer data or customer-specific context.
- The same analysis should use safe categorical values or pseudonymized identifiers.
