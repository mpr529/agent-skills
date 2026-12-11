# COE Review Guidance

Use this as agent guidance when preparing or reviewing an Amplitude tracking plan. Do not paste this full checklist into the artifact unless the user explicitly asks for a reviewer checklist.

## Review Posture

The COE review should help PMs and Engineering improve decision quality, taxonomy consistency, and data safety. It should not turn the tracking plan into a large workbook or encourage teams to track more than they need.

## Review Gates

### Solution Definition / Define Success

At this stage, check whether the PM has enough GSM thinking to proceed:

- Goal is outcome-focused, not feature-delivery language.
- Primary Signal is observable behavior.
- Primary Metric is a reasonable proxy for the signal.
- Directional target/range is stated, even if baseline is unknown.
- Baseline status is explicit.
- Supporting signals are named where useful.
- Business questions are specific enough to drive event selection.

If the GSM is weak, mark the artifact `Early Draft`. Do not block drafting; explain what needs refinement.

### Development / Review Product Analytics Instrumentation

At this stage, check whether PM and Engineering can present the plan together:

- PM and Engineering have discussed the tracking plan.
- Each event maps to at least one business question.
- Existing, modified, and new events are distinguished.
- Events have triggers clear enough for Engineering to validate feasibility.
- Property names, types, sample values, and purposes are defined.
- Open questions are owned by the PM.
- COE alignment warnings are visible.

## Event Review

For each proposed event, ask:

1. What decision does this event support?
2. Which GSM signal or business question does it answer?
3. Is this a workflow milestone or a low-value click?
4. Could this be captured as a property on an existing event?
5. Does a similar Workiva event already exist?
6. Is the trigger specific enough that Engineering can implement it consistently?
7. Would this event still be useful after the first launch review?

Bucket definitions are in the template's field guidance.

## Property Review

For each property, ask:

1. Does this property answer a business question or support segmentation?
2. Is the property value categorical, numeric, boolean, timestamp, duration, or pseudonymized identifier?
3. Is the property reusable across events?
4. Is the property name consistent with Workiva guidance?
5. Is the sample value safe and realistic?
6. Is the property required, optional, or phase-specific?
7. Does the event stay under 20 properties where possible?

If an event needs more than 20 properties, warn the PM and recommend COE review. Do not automatically reject the event.

## Taxonomy Review

Preserve Workiva's existing event naming guidance. Do not recommend changing Workiva's naming standard just because public Amplitude examples use a different syntax.

Look for:

- Duplicate events where one event plus `initiated_from` would work.
- Event names that are too generic to analyze.
- Event names that are too specific to scale.
- Runtime-generated names or values embedded in names.
- Inconsistent property names across similar events.
- New taxonomy patterns that need COE alignment.

## Data Safety Review

Check every property in 3C against the [Data Collection Guidelines](../../references/playbook/data-collection-guidelines.md). Reject or revise anything on its prohibited list and record the substitution in §6 of the artifact.

## Volume And Noise Review

Watch for:

- Tracking every click.
- Multiple events for UI entry points that could be a property.
- Events that support curiosity but not a decision.
- Events that will create dashboards nobody owns.
- Properties added because the workbook has space for them.
- Phase 2 or GA learning goals included in EAP scope.

Prefer the smallest set of events and properties that answers the current business questions.

## COE Alignment Warnings

Flag `COE alignment needed` when the plan includes:

- A new taxonomy pattern.
- A large event set.
- Any event with more than 20 properties.
- Ambiguous decision value.
- Safety or privacy uncertainty.
- Proposed reuse of an existing event with unclear semantics.
- A plan that depends on joining data from another system.
- Any disagreement between PM and Engineering about feasibility or ownership.

Do not mention schema settings in the PM artifact.
