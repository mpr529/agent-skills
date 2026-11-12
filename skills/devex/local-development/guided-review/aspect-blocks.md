# Conditional blocks, and the delta anchor

Read **only when your trigger fires.** Everything here is conditional, which is why it is not
in [`aspect-contract.md`](aspect-contract.md) -- that file is handed to every aspect on every
pass, and four of these five triggers miss most passes.

| Read | When |
|---|---|
| [The delta anchor](#the-delta-anchor) | You are on a re-review -- the brief names a prior commit and a delta |
| [`## INVOKER-INQUIRY`](#-invoker-inquiry----invoker-inclusion-or-question-routed-to-you) | The brief names an invoker inquiry routed to you |
| [`## EVIDENCE-ROW`](#-evidence-row----qa-only) | You are the QA aspect |
| [`## OUTSTANDING`](#-outstanding----what-you-have-not-done-yet-when-asked-mid-run) | The orchestrator interrupts you to ask what is left |
| [Rebuttals](#rebuttals) | The orchestrator comes back with another aspect's contrary evidence |

## The delta anchor

On a re-review the orchestrator gives you the commit the last review was made
against and the delta since it. Findings about code inside the delta need nothing
extra: `delta-anchor: inside-delta`.

A finding about code **outside** the delta must name the specific line *in the
delta* that causes it -- because that is the one class of finding the ratchet lets
through, and "the delta made this reachable" is otherwise available as a
rationalization for anything you happen to have just noticed.

```
- location: connections/ranges.go:20
- delta-anchor: connections/sync.go:140
```

The orchestrator checks that the anchor is populated and that the line it names is
actually in the delta. **A finding that cannot point at a delta line is dropped**,
regardless of how good it is -- offer it as a follow-up ticket in your
`## RATCHETED` block instead. "This area is riskier now" is not an anchor.

Everything else about unchanged code is **🔴-only** on a re-review. Report suppressed
sub-🔴 findings in `## RATCHETED`, one line each, so the human keeps the override.


## `## EVIDENCE-ROW` -- QA only

One per case in the matrix, **including `not run` ones.** The orchestrator renders
the table and computes the bolding, so report values and never formatting.

```
## EVIDENCE-ROW
- case: merge of two overlapping ranges
- how: CI TestMergeOverlap
- result: pass
- at: 8f31c02
- carried: no
- exercises: connections/merge.go, connections/sync.go
- note: none
- source: invoker inquiry IQ-1
```

A `not run` row carries the reason in `note`, and *"invoker unavailable"* is a
legitimate reason -- an unanswered row that quietly disappears is the coverage lie
this whole design works hardest to avoid. Never drop a row because nobody answered.

**`exercises` is the paths the case actually goes through** -- the source files, not the test
file. It is how the orchestrator checks a carry proposal against the delta without re-deriving
what you already know, so on a re-review it is required on every row. One or two paths is
normal; if a row genuinely spans a subsystem, say the directory.

**`at` is the commit the result was observed against, and `carried` says whether it was
observed this round.** On a first pass every row is `carried: no` and `at` is the reviewed
head. On a re-review, a row you did not re-run is `carried: <n>`, where `n` counts the rounds
since it was actually verified, and **`at` keeps that original commit**:

```
- how: wk-local
- result: pass
- at: 8f31c02        # NOT the current head
- carried: 2         # verified two rounds ago
```

Getting this wrong in the safe-looking direction -- stamping `at` to the current head -- is a
false claim that nothing downstream can catch, so the orchestrator treats a carried row with
no original commit as malformed.

**`source` is optional for ordinary rows and required for an invoker-added QA row.** In the
posted evidence table it supplies the `From` cell as `invoker inquiry IQ-1`. It does not
change result bolding.

For an invoker-added security row at Gate 1, append `(invoker inquiry IQ-1)` to
the Threat cell. **Selected-aspect SR inquiry inclusions use the same marker** —
see [`## INVOKER-INQUIRY`](#-invoker-inquiry----invoker-inclusion-or-question-routed-to-you).
Do not add a table column solely for provenance.


## `## OUTSTANDING` -- what you have not done yet, when asked mid-run

The orchestrator asks for this when the human wants to post a *finished* aspect's
findings while you are still working. The author then sees what is still coming instead
of a review that looks complete but is not.

**You are being interrupted, so answer briefly and go back to work.** Do not
re-derive anything, do not re-plan, and do not treat this as a request to hurry.

```
## OUTSTANDING
- aspect: qa-review
- as-of: 6 of 21 cases settled, 4 running, 2 blocked on the acceptance re-run
- eta: ~45 min
- rows:
  | Case | Status |
  |---|---|
  | Each adapter assignment is one-to-one | **not run** — pending |
  | Polling-off stall terminates at the run batch DLQ | running |
  | Acceptance suite, full | **not run** — pending re-run, attempt 2 |
- note: none
```

Three rules, and the first is the one that makes this postable at all:

- **Report status, never results.** A case you have not settled is `not run — pending`,
  and it stays that way even if you expect it to pass. A table of what you *intend* to
  find is a page of hypotheses; a table of what is genuinely outstanding is useful.
- **Only list what was already agreed.** This is the approved plan minus what is
  settled -- not a new plan, and not scope you have thought of since. If the scope
  genuinely needs to change, that is a `## QUESTION`, not a line in this table.
- **Say what you are blocked on**, if anything. "Pending the acceptance re-run,
  attempt 2" tells the author something they can act on; "in progress" does not.

Omitting this is allowed. If you have nothing meaningful outstanding, or answering
would cost more than it is worth, say so in one line and the orchestrator falls back to
the approved plan.


## Rebuttals

The orchestrator may come back with another aspect's contrary evidence: *"QA has a
passing row exercising the path you called dead -- does your finding survive?"*

Answer honestly and briefly. **Dropping a finding is a normal outcome, not a
failure** -- another aspect running the code is better evidence than your reading of
it, and the whole point of running aspects together is that this exchange can
happen before the author sees either version. If it does survive, say precisely what
the other aspect's evidence does not cover.

**Downgrading is often the right answer rather than keeping or dropping.** A defect
that is real but unreachable on any current path is 🔵, not 🔴 -- it was not wrong,
it was mis-severitied, and saying so is more useful than defending the original icon.
Return the new severity and the reason.

You get at most two of these per finding, then a human decides.


## `## INVOKER-INQUIRY` -- invoker inclusion or question routed to you

Read this section **only when the brief names an inquiry for your aspect.** The
orchestrator assigns session-only IDs (`IQ-1`, `IQ-2`, …) in arrival order.

Input shape:

```
## INVOKER-INQUIRY IQ-1
- kind: inclusion
- route: code-review
- scope: selected-aspect
- prompt: Trace every retry caller; check whether batch requests bypass 429 handling.
```

Terminal return shape:

```
## INQUIRY-OUTCOME IQ-1
- aspect: code-review
- scope: selected-aspect
- status: clear | finding | not-settled
- question: Do batch requests bypass the new 429 handling?
- conclusion: Batch and interactive requests share retryRequest; no bypass found.
- evidence: Read retryRequest and all four callers at the pinned commit.
- findings: none
- coverage: Invoker inquiry IQ-1 — batch bypass ruled out; read retryRequest and all four callers.
```

Field rules:

- `kind` is `inclusion` or `question`.
- `scope: selected-aspect | scoped`
- `status` is exactly `clear`, `finding`, or `not-settled`.
- `finding` names the returned `## FINDING n` blocks in `findings`.
- `clear` supplies a truthful `coverage` line and never fabricates a finding.
- `not-settled` supplies the blocker/reason in `conclusion`.
- **SR selected-aspect `kind: inclusion`.** Append exactly one numbered row to
  the supplied threat-model table in your `## COVERAGE` return. That row's **Threat
  cell** states the inclusion and ends with **`(invoker inquiry IQ-n)`** using this
  inquiry's handle — the provenance marker the orchestrator validates on return.
  Do not read the `## EVIDENCE-ROW` section for this; it is QA-only.

### Inquiry worker bounds (`selected-aspect` one-shot and `scoped`)

Both worker types investigate **only** the inquiry `prompt`. Neither returns
`## PLAN`, reruns a full matrix or threat model, claims full-aspect coverage,
or returns findings unrelated to the inquiry. Both return inquiry-relevant
`## FINDING`, `## COVERAGE`, and `## INQUIRY-OUTCOME`, plus `## QUESTION` only
if genuinely blocked.

**Scoped (`scope: scoped`).** **Never return `## EVIDENCE-ROW` or a threat-model
`## COVERAGE` table** — scoped work must not imply a matrix, threat model, or that
the aspect ran. Scoped SR uses a prose coverage clause only, like scoped CR.

**Selected-aspect one-shot (`scope: selected-aspect`).** Same prompt bounds as
scoped for questions; preserves selected sign-off semantics. **`kind: question`**
uses shared bounds only — no `## EVIDENCE-ROW`, even on a selected aspect.

Selected-aspect **`kind: inclusion`** exceptions — **one added row only**, no plan
rerun and no re-investigation of prior rows:

| Route | Extra allowed output |
|---|---|
| QA | One `## EVIDENCE-ROW` for the invoker-added case in `prompt` only |
| SR | One **complete** `## COVERAGE` table (security's existing table contract): the brief carries the **previously approved threat-model table**; **preserve every existing row verbatim**, append exactly **one** numbered invoker-added row for the inclusion (Threat cell ends with `(invoker inquiry IQ-n)`), and settle **only that new row**; `## INQUIRY-OUTCOME` names the row number and terminal outcome |
| CR | (none beyond shared bounds) — prose `## COVERAGE` / `## INQUIRY-OUTCOME` |

A selected-aspect one-shot cannot silently drop, reword, or reinterpret an
invoker-added or prior threat-model row.
