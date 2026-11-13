# Intensifiers (optional)

Optional intensifier. **Default off in guided mode.** Not an aspect and has no
sign-off.

| Intensifier | What it does | When it runs |
|---|---|---|
| **Adversarial audit** | One strong model tries to falsify the **merged slate from every aspect** | After reconcile + prune, before Gate 2 |

Read this at [setup](SKILL.md#intensifiers--opt-in-not-aspects) when offering or when
phrasing preselects `audit`; read again when the merged slate is ready.

**That default, and every offer below, is guided mode's.** Under
[auto mode](SKILL.md#explicit-auto-mode-activation) `audit` is `on` and not optional,
because the audit is the only curation a pass with no Gate 2 gets. The protocol itself
is unchanged ([`auto-mode.md`](auto-mode.md#reconcile-prune-audit)).

## Why this is not an aspect

Aspects are non-redundant lenses with their own markers (`APPROVE`, `QA +1`,
`security +1`). Audit is a quality pass over findings that already exist — it does not
invent a new lens or a phantom sign-off. Treating it as a peer aspect would fight
[reconcile](reconcile.md) (“same gap twice → one finding”).

---

## Adversarial audit — end of pass, all aspects

**After** [reconcile + prune](workflow.md#5-reconcile) (and after any draft resumes for
surviving sketches), **before** Gate 2. One sequential worker reviews the **merged
slate** — code review, QA, and security findings together — and tries to falsify
each row.

Audit does not discover new issues. It only upholds, revises, or drops what is
already on the slate.

### Knobs

| Knob | Allowed | Default | Notes |
|---|---|---|---|
| `audit` | `off` \| `on` | **off** | Can run on a single-pass CR |
| `audit_model` | one Task model slug | strongest available (prefer Opus-class) | **Always sequential** — never parallel with aspect execute |

**Cost line when offering:** one strong-model pass over ~N findings (post-prune
slate size), wall-clock and tokens.

### Explicit phrasing

| Said | Effect |
|---|---|
| "deep audit", "adversarial audit", "audit the findings" | `audit: on` |
| "no audit" | `audit: off` |

On a re-review, default to the prior `audit` knob for this PR; confirm in one line.

### Audit execute

1. Build the candidate list from the **post-prune merged slate** (every aspect that
   contributed). Cap at **30**; overflow goes to a note for the invoker (“N findings
   not audited — prune harder or raise the bar”), not silently dropped as Valid.
2. Launch **one** audit worker with that list only. Philosophy: findings are guilty
   until proven innocent; prefer Skip with evidence over a weak Valid.

   | Verdict | Effect |
   |---|---|
   | `uphold` | Keep; severity unchanged unless orchestrator spot-check fails |
   | `strengthen` | Keep; use revised draft/severity; merge audit evidence into `evidence` |
   | `downgrade` | Keep at lower severity; use revised draft -- **never below the tier the finding's ask implies** |
   | `skip` | Drop from the slate; record reason on the dismissed path |

   **The severity scale bounds the audit, not the other way round.** A finding that requests
   a change, however cosmetic, is 🟢 at least, because 🔵 is the one tier that tells the author
   no action is necessarily wanted. So a `downgrade` to 🔵 is legal only when the revised
   draft **drops the ask** and leaves pure information. Otherwise the audit's options are to
   keep the ask at 🟢 or above, or to `skip` the finding. **A downgrade returned below that
   floor is clamped to the floor** -- 🟢, with the ask intact -- and the clamp is named on the
   row at Gate 2. Auto mode has no walk, so there the row simply posts at the floor. Do not pick between the
   audit and the scale on judgement: the scale wins.

3. **Orchestrator spot-check** — for every non-skip candidate, read cited
   `path:line` (±30, ±50 for 🔴/🟠) and confirm audit evidence exists. Conflict
   with uphold → skip (`wrong`).
4. Hand the surviving slate to Gate 2. Do not re-open aspect discovery.

### Audit worker brief (compact)

```
repo, pr#, pinned sha
candidates (all aspects):
  1|CR|🔴|path:Ln|<claim ≤12w>
  2|QA|🟡|path:Ln|…|Kind: coverage gap
  3|SR|🔴|path:Ln|…
skip_ledger: <ids already dismissed this round — rebut only with new evidence>
severity_floor: a finding that asks for a change stays 🟢 or above. To go to 🔵,
  your revised draft must drop the ask; otherwise keep it at 🟢+ or skip it
```

For each candidate the auditor must: read cited code (±50), search to falsify
(guards, types, tests, matrix evidence), check PR/ticket/author intent, blame on
BASE when guards were weakened, run one targeted repro when behavior is claimed
wrong. Respect security `withheld:` — never expand disclosure. Return one verdict
block per candidate — **no new drive-by findings** in audit mode.

### What audit must not do

- Invent findings or a new aspect
- Post, approve, or edit the branch
- Expand security `withheld:` onto the PR
- Run before reconcile/prune (would audit duplicates and sketches)
- Run after Gate 2 (the human would walk rows that then vanish)

---

## Closing / footer

When audit ran, the pass’s cost line and the review footer (`**Tooling:**`) must say
so, e.g. `audit on` or `audit off`.
