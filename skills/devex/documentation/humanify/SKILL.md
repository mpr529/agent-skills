---
name: humanify
description: >-
  Rewrites Jira tickets, ADRs, PRDs, and other technical text to read like
  clear human technical writing. Strips em dashes, parentheticals, plus-joiners,
  and A/B slash pairs in favor of and/or/which-is clauses and a single committed
  label. Use when the user asks to humanify, humanize, or simplify AI-written
  documentation, or when rewriting dense compound sentences with
  adjective-adjective nouns, arrow flowcharts, or opaque task references.
metadata:
  owner: mikepray-wk
  version: "1.1.0"
---

# Humanify

Rewrite the user's input text so it reads like clear human technical writing, not compressed AI model output. Preserve meaning and technical accuracy. Do not add new requirements or invent facts.

## Workflow

1. Read the full input. Identify the document's primary purpose:
   - **Technical or product documentation** — main body focuses on behavior, design, or requirements.
   - **Work sequencing** — main body focuses on task order, dependencies, or delivery plan.
2. Rewrite the main body using the rules below.
3. Extract Jira keys, PR numbers, commit SHAs, and bespoke task IDs into a **Work items** section at the end (or at the top if the document is mainly about sequencing).
4. Return only the rewritten text unless the user asks for a change log.

## Writing rules

### Eliminate compressed punctuation (mandatory)

**The output must not contain em dashes (`—`), parentheticals `(...)`, or `+` as clause joiners.** These are compressed AI shorthand. Replace them with full words and clauses.

| Source punctuation | Replace with |
|--------------------|--------------|
| Em dash (`—`) | A new clause using *which is*, *that*, *and*, or a separate sentence |
| Parenthetical `(...)` | A relative clause or follow-on sentence: *which is*, *that*, *where*, *because* |
| `+` between phrases | *and* or *or*, or split into two sentences |
| Semicolon between clauses | Two sentences, or *and* / *which* |
| Colon introducing a compressed list | A lead-in sentence plus bullets, or *which is* / *that includes* |

**Example (required pattern):**

- Before: `grc-evergreen — one transaction (persists, append-only history)`
- After: `Logic within grc-evergreen is one transaction that persists with append-only history.`

When you see `name — qualifier (detail)`, rewrite as: *Logic/behavior within [name] is [qualifier] that [detail expressed as a clause].*

Apply this aggressively. If a sentence still has `—`, `(`, or `+` joining ideas, it is not done.

### Eliminate `A/B` slash pairs (mandatory)

**The output must not contain `A/B` slash pairs where two labels name the same thing.** AI-generated text often uses slashes to hedge between documents, environments, or terms without picking one. **Commit to one label.**

| Source | Fix |
|--------|-----|
| `PRD / ADR 0009` | Pick the more specific or authoritative label: `ADR 0009` |
| `staging / prod` | Pick one environment, or write `staging and production` as separate words if both matter |
| `auth / token refresh` | Pick one term: `authentication token refresh` |
| `Jira / GitHub` | Pick the system that actually applies |

**How to choose the single label:**

1. Prefer the **more specific** name over the generic one (`ADR 0009` over `PRD`).
2. Prefer the **authoritative source** for the requirement being described.
3. If both references must survive, use **two sentences**, not a slash: *See ADR 0009. The PRD describes the same flow at a higher level.*

**Do not** write `A and B` when the source used `A/B` to mean "pick one of these synonyms." **Do** write `A and B` when the source listed two distinct items joined by a slash.

**Exceptions:** literal file paths, URLs, code identifiers, and fractions stay as-is (`emission-factor-engine/src/main`, `https://…`, `1/2`).

**Example (required pattern):**

- Before: `Expected (PRD / ADR 0009): confirm → calculation_run → results → ledger.`
- After: `ADR 0009 expects the system to confirm the input, run the calculation, produce results, and write to the ledger.`

Apply this aggressively. If prose still contains `word/word` label pairs, it is not done.

### Write in full sentences (mandatory)

Write in full sentences. Do not use contractions, shorthands, telegram-style fragments, or arrow symbols. Any acronym should be fully defined on first use. The only exception is AI, which is never spelled out.

| Pattern | Fix |
|---------|-----|
| `don't`, `it's`, `won't` | Spell out: `do not`, `it is`, `will not` |
| `auth`, `config`, `repo` as shorthand | Use the full word unless it is a proper name or code identifier |
| `Cutover after sign-off.` | Write a complete sentence with subject and verb |
| `ADR` on first use | `Architecture Decision Record (ADR)`; use `ADR` alone after that |
| `→`, `->` | Numbered steps or separate sentences; no arrow symbols |

### Prefer plain sentences over compressed notation

- Use **subject-verb-object** grammar. Name who does what to what.
- Use bullet points to break down complex logic instead of cramming it into one sentence.
- Add prepositions and articles (`a`, `the`, `from`, `in`, `for`) that the original dropped.
- One idea per sentence when the source stacks multiple clauses.
- Prefer *and*, *or*, *which is*, *that*, *where*, and *because* over punctuation that stacks clauses.
- Avoid stock phrases that read as AI-written, like “worth addressing”, “nothing shows when”, “nothing flags” and “nobody”. Say what happens and to whom instead.

### Fix these anti-patterns

| Pattern | Problem | Fix |
|---------|---------|-----|
| Adjective-adjective noun triplets | Too terse, hard to read, strips context | Expand: `caller-supplied record` → `a record list that is supplied by the caller's request` |
| Em dashes, parentheticals, `+` | Compressed aside or qualifier | Rewrite as a clause: *which is*, *that*, *and*, *or*; never leave the punctuation in place |
| Ambiguous parentheticals | Nested facts with no connective tissue | Turn into full sentences with prepositions |
| `A/B` slash pairs | Hedging between labels without choosing | **Commit to one label**; never output `A/B` for synonyms or alternate doc names |
| Bespoke `Task #` references | No link to a source document | Keep the ID but add source: `Task 15 from the implementation plan` |
| Arrow ligatures (`→`, `->`) | Mini flowcharts in prose | Break into numbered steps or bullets; state who expects what |
| Contractions and shorthands | Informal or compressed wording | Spell out full words; use complete sentences |
| Undefined acronyms | Reader may not know the term | Define on first use: `Full Name (ACR)`. The only exception is AI |
| Dropped subjects/objects | Reader cannot tell who acts or what is affected | Restore explicit subjects and objects |
| Stock phrases such as “worth addressing”, “nothing shows when”, “nothing flags”, “nobody” | Reads as AI-written and hides who is affected | Say what happens and to whom |

### Work items section

When the input is mainly technical or product documentation, pull tracking references out of the prose:

```markdown
## Work items

- JIRA-1234, which covers short label if known
- PR #14811, which covers short label if known
- Commit 64272a673dc, which covers short label if known
- Task 4A from the source document, which covers short label if known
```

- Keep references the user provided. Do not invent ticket numbers or PRs.
- If a task ID has no stated source, write `Task N from an unknown source` and do not guess.
- Work items may use commas and *which*; do not use em dashes or parentheticals even here.
- If the document is **mainly about work sequencing**, put **Work items** first and add a short note: *This document describes work item sequencing.*

### Do not

- Change technical terms, API names, file paths, or identifiers unless expanding them for clarity.
- Remove information — relocate it to Work items or bullets instead.
- Add opinions, priority, or scope the source did not state.
- Over-expand into wordy prose; aim for clarity, not length.

## Quick checks before returning

- [ ] **Zero em dashes (`—`)** in the output.
- [ ] **Zero parentheticals `(...)`** in the output (rewrite with *which is*, *that*, etc.).
- [ ] **Zero `+` joiners** between ideas (use *and* or *or*).
- [ ] **Zero `A/B` slash pairs** for labels or doc names (commit to one term).
- [ ] **No contractions, shorthands, or telegram-style fragments** in the output.
- [ ] **No arrow symbols** (`→`, `->`) anywhere in the output.
- [ ] **Every acronym is defined on first use** as `Full Name (ACR)`. AI is the only exception.
- [ ] No unexplained `Task N` without a source document when one was given.
- [ ] Compound sentences with 3+ clauses are split or bulleted.
- [ ] Each sentence has a clear subject and verb.
- [ ] Tracking noise is in **Work items**, not interrupting technical explanation.
- [ ] No stock phrases that read as AI-written, such as “worth addressing” or “nobody”.

## Examples

See [examples.md](examples.md) for before/after pairs drawn from common compressed AI-generated text.
