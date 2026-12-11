# Frequently Asked Questions

[← Back to Playbook](../README.md)

This Q&A section is designed to address the most common questions teams encounter when working with analytics. Use it as a quick reference to clarify best practices, resolve uncertainties, and accelerate your path to reliable insights.

## Q1: How should we disambiguate a single operation (ie: Open Task) that can be initiated from multiple locations in the UI?

When you have a single operation (ie: Open Task) that can be initiated from multiple locations in the UI, the event name should remain the same (so that all "Open Task" actions are measured consistently), but you should add a property called `initiated_from` that captures the context of where the action was initiated.

**Best Practice:**

- **Event name:** Open Task
- **Property:** `initiated_from`

Example values might be:

- `"left_panel"`
- `"task_list_panel"`
- `"search_results"`
- `"notifications_sidebar"`

**Why use a property instead of multiple events?**

- **Consistency:** Your KPIs remain centered on "Open Task" as a single metric.
- **Flexibility:** Analysts can break down the event by `source_ui` to see distribution and usage patterns.
- **Scalability:** If more entry points are added in the future, you don't need new events, only new property values.

**Example**

This way, dashboards and funnels can show both the total number of "Open Task" actions and their breakdown by UI source.

## Q2: Is there a time/example of when we wouldn't want a property required?

Definitely there are times when we shouldn't mark a property as required. Some examples are:

- A property like `object_id` might make sense as 'required' for "Edit Document" or "Open Task", but not for "Search Performed" (which may not involve a specific object). If it's marked as required, events that legitimately don't have that context will always be flagged as "invalid," cluttering data governance views.
- Some properties are nice-to-have for segmentation but not essential for interpreting the event.
- If a property is sometimes unavailable due to API limitations, user permissions, or external factors (e.g., `referrer_url` might be missing), then requiring it would lead to constant "false positives" in data governance views.
- Related to the previous point, there may be some event properties that make sense to be started out as optional first, then promoted to required once it is confirmed to have reliable data/proven to be useful.

## Q3: Are the verbs somewhat standardized? Is there a list of commonly used ones we should prefer?

*(Answer not provided in source document.)*

## Q4: Example event payload

```json
{
  "event": "Open Task",
  "properties": {
    "initiated_from": "task_list_panel",
    "task_id": "12345"
  }
}
```
