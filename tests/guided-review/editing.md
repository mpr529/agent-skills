# `guided-review` editing method

**What this is.** How to change [the skill](../../skills/devex/local-development/guided-review/SKILL.md) without breaking
it — the judgment you need for an edit no check has an opinion about yet. Method, not
purpose: what the skill is *for* is
[`principles.md`](principles.md), and what must not change is
[`invariants.md`](invariants.md).

**Why this is its own file.** These rules constrain *you*, mid-edit: "restore field-tested
wording from git." An invariant constrains *the artifact*: "`SKILL.md` still contains the
suppressed-sign-off carve-out." Different subjects, and different read moments — this file
once, before you start; that one by ID, when `check.py` prints a failure.

**They are cross-referenced so they cannot drift.** Each method below lists the invariants
that are its checkable residue, each invariant names its method, and `check.py` fails if
either reference dangles ([G1, G2](invariants.md#g-the-harness-itself)).

**Where it comes from.** Every method is a generalisation of a regression that actually
happened between 2026-07-31 and 2026-08-11, and each names the commit. None were invented
for this document.

**How to use it.** Read this before editing the skill, and answer M1 for the change you are
about to make. If a change conflicts with a method, that is allowed — but say so in the
commit message and say why. An unexamined conflict is how all of these started.

---

## M1. Three questions, before any edit

Every regression in the history answers one of these badly. Answer them explicitly.

1. **Who reads this file, and at what step?** Not "who might" — who actually loads it, in
   which branch of the workflow.
2. **Does the trigger that gates this file fire at the moment the rule is needed?**
3. **If this rule silently does not fire, what goes wrong, and would anyone notice?**

**Invariants:** A2, A3, A10.

## M2. Relocation is the dangerous edit, not addition

**Moving text is where the regressions come from.** `1b9d381` deliberately shipped only the
four *additive* items of a review and held back the four *relocations*, on exactly this
basis. `ff9fab1` fixed 13 regressions of which the largest class was excision without
diff-coverage — moving "Decide the relationship" into `reconcile.md` carried the vocabulary
across and dropped three rules that landed nowhere.

- **Treat a move as a delete plus a write, and diff both halves.** What did the source lose
  that the destination did not gain?
- **Prefer adding in place over relocating for tidiness.** Tidiness is not worth a round.
- **After any extraction, compare byte totals before and after.** An anchor sweep does not
  validate an extraction: the botched `early-post.md` slice produced an empty file and
  silently duplicated seventy lines of `posting.md`, and every link still resolved
  (`1b9d381`). A9 now catches this shape; the byte comparison catches the rest.

**Invariants:** A6, A7, A9, A11, A12, B6, C1, C2, D1, D5, F5.

## M3. Restore field-tested wording from git; do not re-derive it

**Paraphrasing is how several regressions went missing** (`ff9fab1`, which restored original
wording from git rather than rewriting it). When text has survived real runs, the specific
words are load-bearing in ways the summary is not. `git log -S'<phrase>'` finds when a
property was deleted, and the deleted text is usually better than what you would write now.

**Invariants:** none. This one cannot be automated — a phrase check sees that *a* sentence is
present, never that it is the right one. It is the reason the invariants file carries the
caution it does.

## M4. Silent success is the failure mode to design against

**A rule that nothing downstream fails on will be skipped, and the pass will look finished.**
Thread mutations were triaged at setup and documented in `posting-to-github.md`, but no step
ever ran them — so re-review quietly stopped resolving threads and reported success
(`4ae34cd`).

- **A rule that must *happen* needs an execution step with an order and a read-back**, not
  just a specification.
- **Make the absence reportable.** The closing message says there were no thread actions
  rather than omitting the line, because an omitted line and a skipped step look identical.
- **When you add a rule, name what fails loudly if it does not fire.** If the answer is
  "nothing", you have written a suggestion.

**Invariants:** D9, F3, F4, F7, G9, G10, G11, B19, B20, B21, E11, E12, F21, F22, F24, C4, F11, F13, F14, B13, B15, D11, F18, E9, E10, B22.

## M5. A rule competes with the text around it

**Nearby examples override a distant sentence.** The identifier-reference rule was one
correct sentence, and every example near it wore backticks, so references picked the
backticks up by proximity and read as deliberate (`4ae34cd`).

- **State the failure mode, not just the rule** — "a backticked identifier is an unlinked
  identifier" does work that "use links" does not.
- **Fix the examples too.** An example is a stronger instruction than a rule.
- **A mechanism documented without its licence reads as licensed.** The uncurated disclosure
  suffix was specified as a format, with a worked example and one parenthetical pointer at the
  fast path that authorises it — so at step 7 it read as an available honesty device and a
  truncated walk posted six marked comments (`8820`, B9). **When you document how to do
  something, say what permits it**, in the file where the doing happens.

**Invariants:** F1, B9, F10, F12, F13, F16, F17, F22, F23.

## M6. Do not use an existing axis as a proxy for a new one

The draft/sketch split originally keyed on severity, which is not a measure of draft cost:
QA's Gaps live at 🟡 and a Gap *is* the deliverable (`ff9fab1`). Severity measures whether
something blocks. When you need a new distinction, add the field.

**Invariants:** E1, E6, E7, F11, B16, B22.

## M7. Two things that look identical need one table, not two sections

**"Nothing moved" and "the push moved nothing" are indistinguishable in the Code axis and
got opposite answers one section apart** (`5289c45`). When a reader can reach either of two
rules from the same observation, they belong in one place with the distinction stated. The
same applies across files: `code-review.md` said read at HEAD while `SKILL.md` said there is
no checkout, and nothing reconciled them (`ff9fab1`).

This is also why an ordering fault is fixed by a consolidating edit rather than a section
patch — patching sections is what produced them.

**A tension the reader has to resolve is one they will resolve in whichever direction the
nearest text points.** Step 6b said to close the walk with nothing left `uncurated` and 6c
said an uncurated finding posts with a marker — one section apart, both true of the same
observation, and the marker won because it had a worked example (`8820`, B9). Two answers to
one question is a rule that fires at random.

**Invariants:** B2, D2, D3, D11, E5, B9, F9, B12, B14, B17, C5, E9, B20, B21.

## M8. A capability limit and a judgment are different, and collapsing them deletes a guard

A *suppressed* sign-off (nobody present can grant it) and an *overridden* clause (someone who
can grant it decided to) look alike and must not share a rule. Treating suppression as
"unblocked" deletes every security blocker on the pass's most common mode (`ff9fab1`);
treating an override as suppression produced a `QA +1` posted above a comment reading
"Blocks: my QA sign-off" (`5289c45`).

**Invariants:** B5, B7, B15.

## M9. Token cost is a correctness property here, not an efficiency one

**A file a layer reads but cannot act on displaces attention, and the rules in it do not
fire.** `4ab1e4c` is filed as a token-efficiency change, and every item in it also repaired a
correctness fault: a rule behind a trigger it could not satisfy, or a rule in a file its
executing layer never reads.

- **Prefer inlining the one clause a reader needs over linking them into another layer's
  file.** A link into `SKILL.md` offers a subagent 78KB for one sentence.
- **When you add to an always-loaded file, check the budget** (`check.py --budgets`), and say
  in the commit message what it cost.

**Invariants:** A1, A4, A5, A8, A10, A11, A12, E2, E8, F18.

## M10. Anything the human must decide needs its own decision slot

Each independent human decision needs its own decision slot — not necessarily its own
question. Through a structured question tool, a decision you did not model has no slot and
vanishes — a more reliable way to lose a step than forgetting a sentence. A structured
multi-select may carry several independent choices only when each has its own option and
**no option is preselected**.

If a gate carries two decisions that cannot share one slate — because one needs detail or
additional options — use a separate prompt for that branch. When a gate carries two
independent decisions that *can* share a slate, model them as one multi-select with one
option per decision.

A gate also needs a non-decision slot. Questions, free text, and an empty
structured submit preserve the gate; they are not alternate spellings of `no`.

A decision slot also needs its **subject on screen**. A structured question shows options,
not the thing being decided on, and in Cursor the form has sometimes appeared without the
text printed before it. So the subject is printed first, the question is the last action of
the turn, and the question's own text restates the identifying line rather than pointing
back at "above". Re-print it before every return to the decision.

**Invariants:** F3, F4, B10, B11, B12, B13, B14, B17, B18, B22.

## M11. Change the check and the invariant together, never the check alone

When `check.py` goes red, the fix is in the skill, or it is in
[`invariants.md`](invariants.md) *and* `check.py` with the reason in the
commit message. Editing the check to make it pass is how the suite becomes decoration.

**And a green run is not evidence the rule fires.** Every automated check reads text. None of
them run the skill. The behavioral evals do, so a substantive change runs them before its PR:
`python3 tests/guided-review/evals/loop.py --name <your-change>` compares the change against
the skill at its merge-base, and its pass-rate table goes in the PR description
([`evals/README.md`](evals/README.md) has when, what it costs, and the full preset).

**Invariants:** G1, G2, G3, G4.
