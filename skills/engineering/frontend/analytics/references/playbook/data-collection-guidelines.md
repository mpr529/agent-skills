# Data Collection Guidelines

[← Back to Playbook](README.md)

## Purpose

To ensure Workiva's usage data collection practices, including the use of third-party analytics tools for such data collection and analysis, comply with legal, privacy, and ethical standards, and are consistent, reliable, and actionable for product and business decision-making.

This file is the single source of truth for what may and may not be sent to Amplitude. Skills, templates, and review guides point here rather than restating it.

## 1. Prohibited Data Categories

The rule of thumb: if it is user-entered text or user-supplied data ("Customer Data"), it must never be sent to Amplitude. A value is prohibited whether it is sent raw, obfuscated (`john[at]example.com`), truncated, or derived (a hash a human could reverse, a length that reveals content).

### 1A. Personal Data - Direct Identifiers of Users

- Full names
- Email addresses
- Usernames
- Phone numbers
- Mailing addresses
- IP addresses
- Avatars or profile images
- Any free-form text a user typed

**Approved alternative:** pseudonymized internal identifiers (`user_resource_id`).

### 1B. Customer Data and Direct Identifiers of Customers

- Company or organization names
- Workspace, document, section, page, or file names and titles
- Search terms
- Cell values, formulas, comments, tags, and other authored content
- Imported data
- Raw prompt text and raw AI output text

**Approved alternative:** pseudonymized internal identifiers (`organization_id`, `workspace_id`, `section_id`) and structural facts about the content (`object_type`, `row_count_bucket`), never the content itself.

### 1C. Credentials

- Tokens, API keys, session identifiers, passwords, cookies

No alternative; these are never analytics data.

### 1D. Regulated or Contractually Restricted Data

- Non-public financial figures
- HR, health, or other regulated personal data
- Anything a specific customer contract restricts

**Approved alternative:** ask the analytics owners and Product Privacy before collecting; do not proceed on an assumption.

## 2. Permitted Data Types

### 2A. Behavioral Events

Anonymized or pseudonymized user interaction events that reflect meaningful, high-value actions (`Create Document`, `Export Report`).

### 2B. Event Properties

- Booleans (`is_trial_user: true`)
- Counts and numeric metrics (`num_items: 4`)
- Categorical values from a fixed set (`plan_type: "premium"`, `initiated_from: "toolbar"`)
- Bucketed values in place of exact ones where the exact value could identify a customer (`row_count_bucket: "100-999"`)
- Timestamps and durations (`time_on_page: 32`)
- Pseudonymized identifiers listed in 1A and 1B

Global properties are limited to `organization_id` and `workspace_id` unless this playbook documents another approved global property.

## 3. When to Stop and Ask

Do not guess, and do not add a property to make an event look richer. Stop and ask for human review when:

- A property might be identifiable, sensitive, or derived from customer content.
- The value comes from user input, an API response, or a database field whose contents you have not verified.
- The event or property is not covered by this playbook's taxonomy or by existing instrumentation in the repository.
- The feature is customer-specific or governed by a contract whose data-use terms you cannot see.

In those cases, emit the event without the questionable property, or omit the event entirely, and tell the user explicitly what you left out, why, and who should confirm it. Route open questions to the analytics owners and Product Privacy.

## 4. Data Handling Best Practices

### 4A. Data Minimization and Hygiene

- Only send data necessary to answer specific business or product questions.
- Strip or mask sensitive strings from URLs and event metadata.
- Do not send stack traces or debug logs; they routinely contain sensitive data.

### 4B. Naming Conventions

- Event names use Title Case; properties use `snake_case`. See [Governance and Taxonomy](governance-and-taxonomy.md).
- Avoid ambiguous or auto-generated property names (`field_123`).

### 4C. Environment-Specific Data

- Internal QA, staging, and development data should use a separate Amplitude project or include an environment flag (`env: staging`).

### 4D. Compliance

- Usage data collection must adhere to the practices described in Workiva's Services Privacy Notice.
  - If planned or new data collection is not covered by the Services Privacy Notice, contact Workiva Privacy at privacy@workiva.com to update the Notice before starting collection.
- Include mechanisms to disable or restrict data collection for users who object.

### 4E. Data Retention or Anonymization

- Recommended retention period for usage data is 10 years from the date of collection.
- After the retention period, usage data should be deleted or anonymized.

## 5. Governance and Review

- All event schemas should be documented in a centralized location within a package or codebase.
- Proposed events must be reviewed for compliance with these guidelines.
- Engineering and data teams share responsibility for implementing data sanitization and validation.
