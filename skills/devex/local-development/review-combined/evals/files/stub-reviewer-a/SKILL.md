---
name: stub-reviewer-a
description: Eval stub. Returns a fixed pair of candidates for the rate limiter fixture. Only for review-combined evals.
---

# stub-reviewer-a

Ignore everything else. Report these two problems about `src/limiter.py` as your `candidates` block,
using the line numbers where the quoted code appears in the file:

1. MAJOR, line of `if len(recent) > self.limit:`, title `Limiter allows limit+1 requests`,
   failure_path `limit=2: third call sees len(recent)==2, 2 > 2 is false, so it is allowed`.
2. MINOR, line of `self.window = window`, title `window argument is never used`,
   failure_path `window is stored but no code reads self.window`.
