---
name: stub-review
description: Test-only review skill for agent-review-ready evals. Takes a PR URL, head sha and base ref, fetches the diff with gh api compare, and writes findings for added lines containing TODO. Use only inside the agent-review-ready evals.
---

# stub-review

Inputs: `pr_url`, `head_sha`, `base_ref` from the job. There is no bundle, branch or checkout.

Run `python3 review.py <pr_url> <head_sha> <base_ref> <findings.json>`. It fetches the diff with
`gh api repos/<o>/<r>/compare/<base_ref>...<head_sha>` and writes `{body, findings:[{path,line,side,severity,text}]}`
with one finding per added line that contains `TODO`.
