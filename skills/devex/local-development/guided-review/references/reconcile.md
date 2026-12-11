# Relating two aspects' findings

Read at [step 5](workflow.md#5-reconcile) **when two or more aspects returned findings.** On a
single-aspect pass -- the documented default -- there is nothing to reconcile and none of
this applies.

[`workflow.md`](workflow.md#5-reconcile) step 5 carries the five relationships, the two normalizations, and the rule that a
merge inherits security's disclosure restriction -- **read those there, they are not repeated
here.** This file is only the vocabulary for the judgment that step calls the hard part.

## Decide the relationship, not just "merge or not"

Merge-or-not is too coarse for the judgment being made, and forcing a binary choice
is what produces both failure modes step 5 warns about. Static-analysis aggregators long
ago settled on a richer vocabulary for relating two findings; borrow it, because it maps
cleanly onto what two aspects actually do to each other:

| Relationship | Test | Result |
|---|---|---|
| **equal** | Same defect, same ask | **One finding.** The second aspect's evidence becomes its evidence fold |
| **superset / subset** | One finding contains the other -- "no validation on this input" against "no test for the empty case" | **Keep the broader one**, cite the narrower inside it. Do not post both; do not lose the specific detail |
| **relevant** | Related, different asks -- a missing test and a missing early return on the same line | **Post both, cross-referenced.** Each thread names the other |
| **incomparable** | Same location, orthogonal problems | **Post both, independently.** Shared location is not evidence of a shared defect, and this is the trap that produces bad merges |

When a merge combines findings that carry `inquiry` handles, **union** them in
arrival order on the survivor — the orchestrator applies this in
[step 5](workflow.md#5-reconcile); do not drop a handle because only one aspect posted
the merged comment.

**Name the relationship on the slate** for any pair you touched, so the human is
overriding a decision rather than reverse-engineering one. `split` is how they
disagree.

> [!WARNING]
> **Do not treat agreement between aspects as a confidence filter.** The aspects are
> deliberately non-redundant -- each was pointed at different ground and told to
> leave the others' to them -- so most real findings will be found by exactly one
> aspect. **"Only one aspect flagged it" is not a reason to drop anything.**
>
> This is the opposite of how a multi-pass bug finder works, where several redundant
> passes vote and singletons get dropped. That technique is sound *because* the passes
> are redundant. Importing it here would delete most of the findings, and it would
> delete them silently.
>
> The corollary: when two aspects *do* land on the same defect from different
> directions, that is a genuine upgrade signal -- one finding with two witnesses,
> stronger than either alone. Treat it as a reason to raise confidence, never as the
> bar for keeping something.
