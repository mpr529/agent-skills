# Governance and Taxonomy

[← Back to Playbook](README.md)

Consistent, trustworthy analytics begin with clear definitions and responsible stewardship. This section outlines how we standardize event naming, define ownership, and ensure our data remains reliable and actionable.

Without strong governance, even the most advanced analytics platform becomes noisy and confusing. Our taxonomy provides a shared language for engineers, product managers, and analysts to describe user behavior. Governance ensures we protect data quality and respect privacy as Amplitude adoption scales.

## Event Naming

We follow a consistent structure to make events discoverable, readable, and analyzable:

### Recommended Format

```
[verb] [object] [context]
```

### Examples

- Create Document From Template
- Update Flow Chart Controls
- Create Flowchart

### Guidelines

- Use Title Case words separated by spaces
- Start with a clear verb (Click, View, Create, Submit)
- Avoid vague terms like "Do action" "Did It"
- When you have a single operation (ie: Open Task) that can be initiated from multiple locations in the UI, the event name should remain the same (so that all "Open Task" actions are measured consistently), but you should add a property that captures the context of where the action was initiated.

#### Best Practice

- **Event name:** Open Task
- **Property:** `initiated_from`
- **Example values might be:**
  - `"left_panel"`
  - `"task_list_panel"`
  - `"search_results"`
  - `"notifications_sidebar"`

#### Why use a property instead of multiple events?

- **Consistency:** Your KPIs remain centered on "Open Task" as a single metric.
- **Flexibility:** Analysts can break down the event by `initiated_from` to see distribution and usage patterns.
- **Scalability:** If more entry points are added in the future, you don't need new events, only new property values.

## Property Naming

Event properties add rich context to events, helping teams answer deeper questions about user behavior. But they must be thoughtfully designed to avoid clutter, inconsistencies, and privacy risks.

Properties provide details about how an event occurred, what it affected, or who performed it. For example:

| Event | Property Key | Property Value |
| --- | --- | --- |
| Create Document | `initiated_from` | Right Click Menu |
| Create Document | `initiated_from` | Shell Menu |
| Create Document From Template | `initiated_from` | Shell Menu |
| Create Flowchart | `solution` | Controls Management Essentials |

These allow you to:

- Segment events by audience, feature, or behavior
- Track variants in A/B tests or feature flags
- Create funnels and retention charts with richer granularity

Keys should use `snake_case` and be reusable across events when possible:

| Key | Description | Type |
| --- | --- | --- |
| `workspace_id` | The workspace identifier | string |
| `initiated_from` | Where the event was triggered from | string |
| `import_total` | How many imports were made | number |

### Do Not

- Send PII (email, names, raw text input)
- Send Customer Data (raw text input, document or section names)
- Dynamic or runtime-generated property names

## Standardized Event Properties

To ensure consistency and clarity across analytics events, we rely on a set of standardized event properties. Some of these properties are automatically populated by our analytics framework, while others must be manually populated by engineers when they are applicable. Together, these properties provide essential context about the what, where, and how of an event, helping downstream consumers (analysts, data scientists, product stakeholders) accurately interpret user behavior.

### Event Properties that are automatically populated

These are filled in by default, requiring no additional work by engineers. (Main wdesk application only — independent applications and server-side integrations will need to enable these properties manually)

#### User ID

- **Definition:** The pseudonymized Workiva identifier for the user. (aka `user_resource_id`)
- **Purpose:** This property links all actions back to a specific individual, letting analytics track behavior across sessions, devices, and time for accurate user journeys and insights.

#### Global Event Properties

**`environment`**

- **Definition:** The deploy environment (apac, eu, us, etc) that the event was emitted from
- **Purpose:** Provides context about which environment the user or system was operating within
- **Examples:** apac, eu, us, wkdev, staging, sandbox, etc.

**`organization_id`**

- **Definition:** The pseudonymized identifier for the organization that was active at the time the event was emitted
- **Purpose:** Provides context about which organization the user had active
- **Examples:** `8e11050f-bc5b-49c4-90e1-e2c37b6b63c9`

**`workspace_id`**

- **Definition:** The pseudonymized identifier for the workspace that was active at the time the event was emitted
- **Purpose:** Provides context about which workspace the user had active
- **Examples:** `QWNjb3VudB8yMDAx`

### Event Properties that are intended to be automatically populated, but not yet available

These will be filled in by default once instrumentation is complete:

**`initiated_source`**

- **Definition:** Differentiates whether an event was triggered by a user action or a system-initiated process.
- **Purpose:** Prevents misinterpretation of activity by clearly distinguishing between end-user behavior and background/system automation.
- **Examples:**
  - `"user"` → A person manually deleted a row in a spreadsheet.
  - `"system"` → A nightly cleanup job archived old documents.
- **When to use:** Required whenever an action can originate from both user and system activity.

### Event Properties that are manually populated, when applicable

These must be explicitly included by engineers depending on the event context:

**`initiated_from`**

- **Definition:** Identifies where in the UI the event was triggered.
- **Purpose:** Disambiguates events that can be initiated from multiple locations in the application. This helps teams understand the relative value of different entry points.
- **Examples:**
  - `"sidebar_panel"` vs. `"main_dashboard"` for an Open Task event.
  - `"context_menu"` vs. `"toolbar_button"` for a Delete File event.
- **When to use:** Required when the same action is possible from multiple UI surfaces.
