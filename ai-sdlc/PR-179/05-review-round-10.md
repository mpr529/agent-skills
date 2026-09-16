# Review Round 10

**Skill:** code-review — "Multi-dimension review across correctness, efficiency, simplification, and test coverage. Findings adversarially verified before reporting." (extra round, gate re-run after round 9 found MAJOR findings — drawn from `gate_pool`)
**Approved:** false
**Fix commit:** 211da7e

### Fixed
- [MAJOR] Round 9's fix derives `{K}` from the highest `(attempt N)` found anywhere in commit history reachable from `HEAD`, which is scoped to the PR's entire lifetime rather than the current conflict episode. A conflict resolved in 2 attempts weeks ago permanently inflates `{K}` for any later, unrelated conflict — the new episode's very first attempt would compute `K=3`, already past the default cap of 2, so the skill would report the episode as instantly exhausted without ever attempting it. → Added a small persisted boundary marker (`{audit_dir}/PR-{N}/00-last-conflict-resolution.md`, holding just the resolving commit's SHA) written once each time an episode fully resolves. `{K}` is now derived from matching commits *since that marker's SHA* (or, if the marker doesn't exist, from the full history — which is provably safe in that case, since the marker can only be absent when no prior episode has ever fully resolved).
- [MAJOR] The `UNKNOWN` mergeable-status handling ("wait briefly and re-check") had no retry bound or environment-capability fallback, unlike Step 5's explicit polling-primitive-or-stop guidance for its own analogous pending-state case — risking an unbounded loop in a single turn or inconsistent behavior across implementations. → Reworded to mirror Step 5 exactly: use a background polling/watch primitive if the environment provides one, otherwise stop and tell the user to re-invoke once GitHub finishes computing mergeability.

### Deferred
- [MINOR] Item 6's fetch/merge/resolve/test/commit/push/cap logic is nested inside Step 0 rather than broken out into its own top-level step (the way Step 5's comparably complex CI-fix loop is). Restructuring this would mean renumbering every subsequent step (1→2, ..., 7→8) and updating all of their cross-references and Finalization's numbering — a much larger, disruptive change to the whole document's structure than fixing this specific feature's logic, and outside the scope of reviewing what's new in this commit.

### Summary
Round 9's fix closed the always-`K=1` bug but introduced a narrower, real cross-episode contamination bug in the same counting logic — now fixed with a minimal persisted boundary marker mirroring the same pattern Step 5 already uses for its own per-episode CI-fix counter. The `UNKNOWN`-handling gap is also closed. The structural-placement suggestion is a legitimate readability improvement but requires a much larger renumbering refactor across the whole file, so it's deferred as out of scope for this fix.
