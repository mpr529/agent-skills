# Review Round 10

**Skill:** philip-review — "Senior dev persona (15yr exp): unimpressed, looks for production bugs, edge cases, security gaps, and maintenance nightmares. Severity-rated CRITICAL/MAJOR/MINOR."
**Approved:** false
**Fix commit:** 8f04dc4

### Fixed
- [MAJOR] SKILL.md Step 2 resume logic: the "complete artifact" branch said "resume from round N+1" but was silent about what to do when N+1 exceeds the configured rounds list (i.e., gate re-runs were in progress). A model resuming from an interrupted gate re-run sequence would have no instruction connecting it to gate_pool or the Final gate section's skill-selection logic → added explicit note: if N+1 exceeds configured rounds, treat it as a gate re-run and follow the Final gate section to determine whether to re-run and which skill to select.

### Deferred
(none — all prior deferred MINOR items remain deferred)

### Summary
Gate re-run Round 10 (last allowed — max_rounds: 10). One MAJOR gap in the resume logic: the complete-artifact resume path didn't connect "N+1 beyond configured rounds" to the gate re-run continuation logic. Without this fix, a model resuming from between gate re-runs would know to start round N+1 but not which skill to use, since gate_pool selection is only described in the Final gate section and there was no bridge from the resume logic to it. Fixed by adding an explicit note in the third resume bullet.
