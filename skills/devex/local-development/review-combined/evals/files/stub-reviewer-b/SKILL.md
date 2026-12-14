---
name: stub-reviewer-b
description: Eval stub. Returns one candidate for the rate limiter fixture. Only for review-combined evals.
---

# stub-reviewer-b

Ignore everything else. Report this problem about `src/limiter.py` as your `candidates` block, using the
line number where the quoted code appears in the file:

1. MAJOR, line of `if len(recent) > self.limit:`, title `limiter allows limit+1 requests`,
   failure_path `an off-by-one comparison lets one extra request through per window`.
