# Code Review Guide: Analytics Instrumentation

[← Back to Playbook](README.md)

## Purpose

This guide helps engineers review analytics-related code changes with consistency, accuracy, and business value in mind. It ensures that event tracking is:

- Precise and purposeful
- Adheres to legal and security guidelines
- Adhere to data taxonomy

## Review Checklist

### 1. **Clarity & Purpose**

* **Is the event meaningful?**
  Is there a clear reason this event is being captured? Does it answer a business or product question?
* **Is the event too granular or too vague?**
  Over-tracking leads to noise; under-tracking leads to blind spots.
* **Event name and properties make sense?**
  Readable, expressive, and understandable by _**non-engineers**_.


### 2. **Event Naming & Structure**

* **Follows the taxonomy convention** (e.g. `Verb Object`: `Create Document`, `Applied Filter`)
* **Uses Title Case** as defined in [Governance and Taxonomy](governance-and-taxonomy.md).
* **Avoid typos or inconsistencies** in event/property names
* **Are enums or constants used for repeatable values?**

> 🛑 *Red flag: Hardcoded string literals scattered throughout the codebase. Centralize for discoverability and ease of maintenance*

### 3. **Properties & Context**

* **Are all relevant event properties included?**
  E.g., `Page Viewed` should include `page_name`, `referrer`, etc.
* **Avoid overloading the event with unnecessary properties**
* **Check for consistent property casing (snake\_case)**
* **Does the code include UI context where needed?**
  (e.g., ui location: toolbar vs context menu)

### 4. **Placement & Timing**

* **Is the event emitted at the right moment?**
  Before or after an action completes?
* **Is it possible the event could be missed or double-fired?**
* **Does the event fire on every render or re-render?** (😬 bad!)
* **Is the event debounce/throttle logic appropriate if applicable?**

### 5. **Security & Privacy**

* **Every property value passes the [Data Collection Guidelines](data-collection-guidelines.md)** - no PII, customer content, credentials, or regulated data
* **Data is de-identified where necessary** (pseudonymized identifiers, not hashed customer values)
* **Usage aligns with [Security Risks and Controls](security-risks-and-controls.md)**

---

### 6. **Testability**

* **Are there unit or integration tests for the analytics code?**
* **Is the event testable in local/dev environments?**
* **Can QA or Product verify it in Amplitude/GA/etc.?**

---

### 7. **Code Quality & Reusability**

* **Use of Workiva Analytics SDK or helper functions**
* **Avoids repeated boilerplate instrumentation**
* **No analytics logic in deeply nested UI code** unless necessary
* **Centralized constants for event names and property keys**

### 8. **Documentation & Communication**

* **Is the event schema documented?**
* **Was Product/Data/Analytics consulted if needed?**

## 🔄 Example Review Comment

```ts
const event = {
  event_type: "Document Opened",
  properties: {
    "user_email": session.user_email,
    "ui_location": "All Files",
  },
};

analytics.track(event);
```

> **Review Comments:**
> * Let's remove `user_email` to avoid sending PII.
> * Consider using snake_case for property names: `ui_location` ✓
> * Should we include `document_id` (hashed) or `document_type` as properties?
> * Event name follows our taxonomy convention ✓
