# Ticket: QAF-2718

**Repository:** Workiva/agent-skills

Ticket: QAF-2718
Type: Task
Status: New
Priority: Major
Components: (none)
Labels: QAF

Summary: Add pr-lifecycle skill: full 00-06 audit trail, pr-prepare covers only step 05

Description:
h3. Summary

Adds pr-lifecycle, a new skill (agent-skills repo) that maintains the full 00-06 ai-sdlc/PR-{N}/ audit trail across a PR's entire lifecycle -- dispatch, ticket snapshot, plan, implementation log, CI result, code review, and QA. pr-prepare on its own only ever covered step 05 (code review); pr-lifecycle covers the rest and delegates to pr-prepare for that one step.

h3. Details

- Stateful, single-command invocation: advances through every satisfiable step in one call, only stopping at a genuine blocker needing human input.
- CI step supports precedent-backed dismissal of known-false-positive GitHub code-scanning alerts (e.g. Semgrep OSS), and tool-agnostic autonomous waiting via a background poll/watch primitive where available.
- Enforces draft-PR discipline: converts a PR to draft on first run (unless it already went through real review before the audit trail existed) and only marks it ready for review once the full pre-review pipeline -- including pr-prepare's own gate -- has passed clean.
- Validated end-to-end against real baymax PRs (#234, #267) during development, which surfaced and fixed several real gaps (invocation model, qa_paths defaults, draft-status edge cases) before merge.

h3. PR

https://github.com/Workiva/agent-skills/pull/179

Comments:
(none)
