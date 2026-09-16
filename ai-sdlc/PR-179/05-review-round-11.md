# Review Round 11

**Skill:** code-review — "Multi-dimension review across correctness, efficiency, simplification, and test coverage. Findings adversarially verified before reporting." (extra round, gate re-run after round 10 found MAJOR findings — drawn from `gate_pool`)
**Approved:** false
**Fix commit:** bd0a289

### Fixed
- [CRITICAL] Round 10's fix ("creating `{audit_dir}/PR-{N}/` first if it doesn't exist yet") permanently defeats Step 1's own trigger, which is directory-existence, not file-existence. A pre-bootstrap conflict would create the directory containing only the marker file, so Step 1 would never fire again (its precondition, "`{audit_dir}/PR-{N}/` doesn't exist yet", is now permanently false) — `00-dispatch.md`/`README.md` never get written and the entire lifecycle deadlocks before Step 1 forever. → Removed the early directory-creation clause entirely: the marker is now only written if `{audit_dir}/PR-{N}/` already exists. If it doesn't, this is provably the PR's very first episode (Step 0 fully gates Step 1, so bootstrap can't have already happened without this conflict already having cleared), so skipping the marker here is safe — Step 1 will create the directory on this same pass, and any later episode will find it already in place.
- [MAJOR] The anchor SHA (`00-last-conflict-resolution.md`'s contents) had no rebase/force-push safety net, unlike Step 4's identical anchor problem which explicitly falls back to a different base when the recorded commit is no longer reachable. If the branch is rebased between episodes, `git log {ANCHOR_SHA}..HEAD` either errors (pruned object) or silently computes a misleading range (object still exists but isn't an ancestor). → Added an ancestry check (`git merge-base --is-ancestor {SHA} HEAD`) before trusting the anchor; if it's no longer an ancestor, fall back to treating the anchor as unset, mirroring Step 4's own fallback for the same class of problem.
- [MAJOR] The bulleted list instructed committing the resolution *before* the sub-bullets that derive `{K}` — the value the commit message itself must contain. Followed top-to-bottom, an agent would commit without a computed K and have no sanctioned way to fix the message afterward. → Reordered: `{K}` is now derived before the commit step, and the commit step explicitly includes the tag.
- [MINOR] The UNKNOWN-handling text claimed to "mirror Step 5's polling-primitive-or-stop pattern exactly," overstating the parity — Step 5's pattern relies on `gh pr checks --watch`, a single command that blocks and polls on its own; no `--watch` equivalent exists for `mergeable`, so a literal reading of "exactly" could lead an agent to look for a primitive that doesn't exist. → Reworded to say a polling primitive (if available) must wrap repeated `gh pr view` calls itself, rather than claiming an exact parallel.

### Deferred
- None.

### Summary
Round 10's fix for cross-episode contamination introduced a critical regression (permanently defeating Step 1's bootstrap trigger) plus a rebase-safety gap and an ordering bug in the same bulleted list. All are fixed directly in the prose, closely mirroring existing patterns elsewhere in the file (Step 1's own file-existence-based triggers, Step 4's rebase fallback, Step 5's polling guidance) rather than inventing new conventions.
