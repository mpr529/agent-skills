---
name: stub-review
description: Test-only review skill for agent-review-ready evals. Reads a review bundle (pr.diff and meta.json) and writes findings for added lines containing TODO. Use only inside the agent-review-ready evals.
---

# stub-review

Review ONLY `<bundle_dir>/pr.diff` for the PR described in `<bundle_dir>/meta.json`. Do not use a branch,
working tree or checkout.

Run `python3 review.py <bundle_dir> <findings.json>`. It writes `{body, findings:[{path,line,side,severity,text}]}`
with one finding per added line that contains `TODO`.
