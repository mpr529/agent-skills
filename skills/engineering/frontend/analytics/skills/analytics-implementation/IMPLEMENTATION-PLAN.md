# IMPLEMENTATION-PLAN.md: [Initiative / Feature Name]

## 1. Header
**Owner:** [Engineer implementing]
**PM Partner:** [PM who owns the analytics plan]
**Source Plan:** [Path or link to ANALYTICS-PLAN.md]
**Repos In Scope:** [Repo names]
**Status:** Awaiting Review | Approved | In Progress | Complete
**Pull Request:** [Link, once implementation starts]
**Last Updated:** [Date]

## 2. Scope From The Analytics Plan
**Implementing now:** [Track Now events]
**Explicitly not implementing:** [Deferred or removed events, with the plan's reason]

## 3. Instrumentation Mechanism
**Helper / hook / service:** [Name]
**Defined in:** [Repo / path / symbol]
**Call pattern:** [How an event is emitted here, one short example]
**Legacy / parallel pipeline:** [None, or name it and state whether new events must dual-send]
**Code map basis:** [Tool used and revision read, e.g. local clone at `<SHA>`, or Sourcegraph index of `<branch>`]

## 4. Event Implementation Map
| Event Name | New / Modified / Existing | Trigger | Code Location (repo / path / symbol) | Properties To Send | Evidence |
| --- | --- | --- | --- | --- | --- |
| [Event Name] | New | [User action that fires it] | [Repo / path / symbol] | [Property list] | [How this location was confirmed: tool used, and the revision read] |

## 5. Property Sourcing
| Property | On Events | Value Source At Call Site | Type | Safe? |
| --- | --- | --- | --- | --- |
| `property_name` | [Event Name] | [Where the value comes from in code] | string | Yes |

Re-check data safety here, not only in planning: the call site has access to real values. Every row must pass the shared Data Collection Guidelines (`references/playbook/data-collection-guidelines.md` in the analytics skill).

Re-check event volume here too. If a trigger fires on every keystroke, scroll, drag, or re-render, do not instrument it raw — it will dominate the feature's event volume and usually carries user-entered text as well. Prefer the committed-state signal (the checkbox, the blur, the save) or an explicit debounce, and record which you chose and why.

## 6. Reuse And Conflicts
- [Existing event or property to reuse instead of adding a new one]
- [Naming collision or inconsistency found in code]
- [Event name carrying live data but with no emit call in this code path]

**Live data does not prove the code path.** An event name can carry data in Amplitude while nothing in the repo emits it, because a legacy pipeline feeds it instead. Before treating an event as "already exists, just add a call site," search the repo for the literal event name. If nothing emits it, that is a pipeline-ownership decision for COE, not an implementation task.

## 7. Gaps And Open Engineering Questions
- [Event whose trigger location could not be confirmed]
- [Property with no available value at the call site]
- [Place where the plan does not match how the code actually works]
- [Event whose live data arrives through a pipeline other than the one this plan uses]

## 8. Verification Plan
- [How to confirm each event fires with the correct properties]
- [Amplitude development branch used for validation]
- [Repo checks that must pass: analyzer, formatter, unit tests - name the actual commands]
- [Who validates before this plan is marked Complete]

State plainly what has and has not been verified. Automated checks do not prove an event fired; only a runtime check against the Amplitude development branch does.
