# Ticket: QAF-2717

**Repository:** Workiva/agent-skills

Ticket: QAF-2717
Type: Task
Status: New
Priority: Major
Components: (none)
Labels: QAF

Summary: pr-prepare: require_clean_gate should loop until CRITICAL/MAJOR clear, not zero findings

Description:
h3. Summary

require_clean_gate: true in the pr-prepare skill (agent-skills repo) currently loops the final review gate until a round finds literally zero findings of any severity -- a MINOR-only round still keeps it re-running. That's stricter than intended: MINOR issues should still always get fixed when caught, but shouldn't by themselves force another gate re-run.

h3. Fix

Changed the termination condition to "zero CRITICAL/MAJOR findings" -- a round with only MINOR findings (fixed) now ends the loop. Severity is read directly from the round's own artifact ([CRITICAL]/[MAJOR] tags in its Fixed section), not inferred from whether a fix commit exists.

h3. PR

https://github.com/Workiva/agent-skills/pull/180

Comments:
(none)
