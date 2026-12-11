---
name: analytics-implementation
description: Use when an ANALYTICS-PLAN.md exists and the work is turning it into instrumentation - locating the code that must change, writing IMPLEMENTATION-PLAN.md, or coding and wiring the planned Amplitude events, properties, and call sites.
metadata:
  owner: FEDX
  version: "2.0.0"
---

# Analytics Implementation

Turn an approved `ANALYTICS-PLAN.md` into an `IMPLEMENTATION-PLAN.md` that states exactly where code must change, and then, once that plan is approved, into the instrumentation itself.

Steps 1 through 4 produce the plan. **Do not write instrumentation code before Step 5**, which requires explicit approval of the plan first.

**Prerequisite:** an `ANALYTICS-PLAN.md` must exist. If it does not, stop and follow [`analytics-planning`](../analytics-planning/SKILL.md) first.

For SDK setup and call patterns, read [`add-analytics`](../add-analytics/SKILL.md); it selects the one reference file for the project's language and type. Every property must pass the [Data Collection Guidelines](../../references/playbook/data-collection-guidelines.md); re-check them in Step 3, where the call site shows the real values.

## Step 1 - Translate the plan

Read the current `ANALYTICS-PLAN.md` and extract only what is in scope:

- Every event bucketed `Track Now`, with its trigger description, properties, and business question.
- Whether each event is `Existing`, `Modified`, or `New`.
- The property details: type, sample value, and phase.

Leave `Defer` and `Consider Removal` events out. Do not invent events, properties, or naming the plan does not call for. If the plan is ambiguous, record the ambiguity as an open question instead of resolving it yourself.

## Step 2 - Locate the code

Find where the instrumentation belongs before writing anything. Answer these, whatever tool you use:

- How does this codebase already send Amplitude events? Name the helper, hook, wrapper, or service and the file that defines it.
- Is there a legacy or parallel analytics pipeline alongside Amplitude? If so, does existing code dual-send to both?
- Where is the user action behind each `Track Now` event handled? Name the file and symbol.
- Which of the plan's events or properties already exist in code, and under what names?
- Where do the values for each proposed property come from at that call site?

**Hard gate - evidence, not tooling.** Every code location in the plan must be confirmed by opening the file and reading the relevant symbol at a known revision (commit SHA for a local clone, indexed branch for a remote index). Never record a path you have not read, and never promote a search snippet to a code location without opening the file.

If the code you need is in the project directory you were given, read it directly and skip the next sentence. If it lives elsewhere (another repo, a remote index), read [references/locating-code.md](references/locating-code.md) for how to reach it and what to do when you cannot.

## Step 3 - Write IMPLEMENTATION-PLAN.md

Create `IMPLEMENTATION-PLAN.md` in the target repo alongside `ANALYTICS-PLAN.md`, copying the structure in [IMPLEMENTATION-PLAN.md](IMPLEMENTATION-PLAN.md). All eight sections are required. Sections 5 through 8 carry guidance inline about data safety, event volume, live-data-versus-code-path, and verification; read it before filling the tables.

Always write the plan before asking anything. Missing infrastructure (no SDK installed, no feature-flag client, no session object, a property with no source) is §7 content with an owner named, not a reason to stop at Step 2. The user reviews one document with the gaps in it, not a list of questions in chat.

## Step 4 - Stop for review

Do not start building. Give the user a short summary covering:

- How many `Track Now` events are in scope, and how many have a confirmed code location.
- The instrumentation mechanism you will use.
- Anything in Gaps that needs a PM or Engineering decision.

Then ask them to review `IMPLEMENTATION-PLAN.md` and wait for explicit approval before writing any instrumentation code.

## Step 5 - Build

Only after the user has explicitly approved `IMPLEMENTATION-PLAN.md`.

**Match the codebase, not the plan's prose.** If existing code already decides what counts as a real change for an action, mirror that same comparison in the analytics path so event counts cannot drift from the changes users actually made. If existing analytics methods dual-send to a legacy pipeline and yours deliberately do not, say so in a code comment and in the PR body.

**Commit and PR.** Stage changed files by name (never `git add -A` in a repo with generated artifacts), one commit per logical change with the ticket key prefixing the subject, draft PR unless told otherwise. The PR body describes what was implemented and what was left blocked, with the reason for each blocker.

**Verify before claiming.** Run the repo's analyzer, formatter, and the test suites covering the packages you touched. If the toolchain is not installed locally, say so and treat CI as the gate; wait for it and read the results. Never write a verification claim you have not confirmed, and correct any earlier claim a later check invalidates. Automated checks do not prove an event fired; only a runtime check against the Amplitude development project does.

**Findings during the build still go back to planning.** When writing code surfaces something searching did not, update `IMPLEMENTATION-PLAN.md` §7 in place with the finding and who owns the decision. Implement what is unblocked and leave the rest blocked: a partial implementation with documented blockers beats a complete one built on guesses.

## Deviations, at any step

If implementation would have to deviate from `ANALYTICS-PLAN.md` (a different event name, a property with no available value, an event that cannot fire where the plan assumes, a value that is hardcoded and therefore uninformative), do not resolve it in code. Record it in Gaps and send it back to [`analytics-planning`](../analytics-planning/SKILL.md). This applies during the build in Step 5 exactly as it does while writing the plan.
