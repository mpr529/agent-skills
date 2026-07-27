# Data Collection Guidelines for Analytics

Analytics instrumentation at Workiva must follow the **Data Collection Guidelines**, which are linked from the [Amplitude Playbook](https://github.com/Workiva/analytics/tree/master/docs/playbook) and the "Enabling Analytics" tutorial. Agents adding or modifying analytics are held to the same expectations as engineers instrumenting by hand.

Customers frequently place contractual restrictions on identifiable usage data. In some contracts Workiva may only use de-identified or anonymized usage data for anything beyond providing customer services and support. Every event and property that is added has to hold up under those restrictions.

## Do not send

- Personal or personally identifiable information: names, email addresses, usernames, phone numbers, mailing addresses, IP addresses, avatars, or free-form text a user typed.
- Customer content or anything derived from it: document, spreadsheet, or report titles, cell values, comments, file names, formulas, tags, or search queries.
- Credentials and secrets: tokens, API keys, session identifiers, passwords.
- Sensitive categories: financial figures, non-public financial reporting data, HR data, health data, or anything covered by a regulatory regime.
- Data a customer contract restricts, or any field whose authorization to collect you cannot confirm.

## Prefer instead

- Opaque, non-reversible identifiers that are already approved for analytics, such as `organization_id` and `workspace_id`.
- De-identified or anonymized values: hashed or surrogate identifiers, counts, durations, booleans, enums, and bucketed ranges (for example `row_count_bucket: '100-999'` rather than an exact count tied to a single customer document).
- Structural facts about the interaction rather than its content: `object_type`, `initialized_from`, `command`, `surface`, `result: 'success' | 'error'`.

## Follow the approved patterns

- Use event and property names that already exist in the [Amplitude Playbook](https://github.com/Workiva/analytics/tree/master/docs/playbook) taxonomy before inventing new ones.
- Reuse the property shapes used elsewhere in the codebase being instrumented. A new property name that duplicates an existing concept is a review finding, not a convenience.
- Keep global properties limited to the required `organization_id` and `workspace_id` unless the Playbook documents an additional approved global property.

## When to stop and ask

Do not guess, and do not invent a property to make an event look richer. Stop and ask for human review when:

- A property might be identifiable, sensitive, or derived from customer content.
- The value comes from user input, an API response, or a database field whose contents you have not verified.
- The event or property is not covered by the Playbook taxonomy or by existing instrumentation in the repository.
- The feature is customer-specific or governed by a contract whose data-use terms you cannot see.

In those cases, emit the event without the questionable property (or omit the event entirely) and tell the user explicitly what you left out, why, and who should confirm it. Analytics event and property additions are expected to be reviewed against customer data-use restrictions and approved data collection patterns before they ship; route open questions to the analytics owners and Product Privacy.
