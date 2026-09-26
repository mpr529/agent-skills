# Agent Instructions: Amplitude Playbook

Instructions for AI coding agents working in the Analytics repository or on analytics instrumentation tasks.

## When to Consult the Playbook

Read the playbook before making or reviewing changes that involve:

- Adding, modifying, or removing analytics events or properties
- Initializing or configuring the Analytics SDK
- Autocapture or precision instrumentation
- Data privacy, PII, or customer data handling
- Amplitude branches, tracking plans, or governance
- Code review of analytics-related pull requests

If the task touches analytics in any way, start with [README.md](README.md) and follow the routing table below.

## Document Hierarchy

Use documents in this order when guidance conflicts:

1. **SDK reference files in the `add-analytics` skill** — `skills/add-analytics/references/` (relative to the `analytics` skill root, two directories above this playbook). One file per language and project type, verified against the package source. These win over any code sample in this playbook.
2. **This playbook** — organizational policy, taxonomy, compliance, and process.
3. **[Code Review Guide](code-review-guide.md)** — PR review checklist.

Playbook code samples may reflect an older API surface. When writing SDK code, follow the `add-analytics` reference files.

## Task Routing

| Task | Read first |
| --- | --- |
| Define what to track or plan instrumentation | [getting-started.md](getting-started.md) |
| Add tracking to an application, library, package, or MFE | The `add-analytics` skill (`skills/add-analytics/SKILL.md`), which selects the language and project-type reference file; this playbook's [engineering-guide](engineering-guide/README.md) only for policy context |
| Name an event or property | [governance-and-taxonomy.md](governance-and-taxonomy.md) |
| Decide what data can be sent | [data-collection-guidelines.md](data-collection-guidelines.md) |
| Configure SDK security settings | [security-risks-and-controls.md](security-risks-and-controls.md), [engineering-guide/web-application-authors.md](engineering-guide/web-application-authors.md) |
| Review an analytics PR | [code-review-guide.md](code-review-guide.md), then [governance-and-taxonomy.md](governance-and-taxonomy.md) and [data-collection-guidelines.md](data-collection-guidelines.md) |
| Handle accidental PII ingestion or delete data | [data-deletion.md](data-deletion.md), [compliance-and-risk-management.md](compliance-and-risk-management.md) |
| Disambiguate UI entry points for the same action | [appendices/faq.md](appendices/faq.md), [governance-and-taxonomy.md](governance-and-taxonomy.md#event-naming) |
| Determine application vs library responsibilities | [appendices/glossary.md](appendices/glossary.md) |

## Non-Negotiable Rules

Agents must enforce these constraints in all analytics work. Do not suggest code that violates them.

### Data privacy

Every event and property must pass [data-collection-guidelines.md](data-collection-guidelines.md). That file holds the complete prohibited and permitted lists and the rule for when to stop and ask for human review; it is not restated here.

### Naming

- **Events:** Title Case, `[verb] [object] [context]` (e.g., `Create Document From Template`)
- **Properties:** `snake_case` (e.g., `initiated_from`, `workspace_id`)
- Use a property like `initiated_from` to disambiguate UI context — do not create separate events for the same user action from different locations
- See [governance-and-taxonomy.md](governance-and-taxonomy.md)

### Security and SDK configuration

- Applications initialize the SDK once at bootstrap — libraries use the API only, never `sdk`
- Required controls: `SafeEventPlugin`, disabled `attribution`/`fileDownloads`/`formInteractions`, `trackHistoryChanges: 'pathOnly'`
- Use environment-appropriate API keys and proxy `serverUrl` values
- See [security-risks-and-controls.md](security-risks-and-controls.md)

### Architecture

- **Applications** initialize and configure analytics
- **Libraries and MFEs** emit events through the shared API without owning configuration
- See [appendices/glossary.md](appendices/glossary.md)

## Workflow Expectations

When helping with instrumentation end-to-end, follow the playbook process:

1. **Tracking plan** — PM defines events and properties with business justification ([getting-started.md](getting-started.md#step-1-defining-the-tracking-plan))
2. **Amplitude branch** — PM creates events in the development project branch ([getting-started.md](getting-started.md#step-2-product-management-creates-branch))
3. **Implementation** — Engineering instruments in lower environments first ([getting-started.md](getting-started.md#step-3-technical-implementation--data-ingestion))
4. **Validation** — Test with Ingestion Debugger, User Lookup, or the Amplitude Chrome Extension ([engineering-guide/web-library-authors.md](engineering-guide/web-library-authors.md#support--debugging))
5. **Dashboards** — PM builds visualizations in the assigned team space ([appendices/amplitude-spaces.md](appendices/amplitude-spaces.md))

## Gaps and TBD Sections

The following playbook sections are incomplete. Do not invent guidance — flag these to the user and rely on getting-started docs or source code instead:

- [engineering-guide/mobile-authors.md](engineering-guide/mobile-authors.md)
- [engineering-guide/microservice-authors.md](engineering-guide/microservice-authors.md)
- FAQ Q3 (standardized verbs list)
- Glossary entry for "Package"

## Related Resources

- Playbook index: [README.md](README.md)
- Package source and docs: [github.com/Workiva/analytics](https://github.com/Workiva/analytics)
- Support channel: `#support-analytics`
- Amplitude COE for branch merges: `#ate-amplitude`
