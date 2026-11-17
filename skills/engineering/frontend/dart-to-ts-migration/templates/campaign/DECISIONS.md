---
schema_version: 2
planning_mode: unset
---

# Decisions: `<candidate>`

Every decision that shapes this plan: each question you asked, with the answer
and the person who gave it, and each decision you made without asking, with
your reasons. Write an entry before you ask the question, and complete it when
the answer arrives.

This file exists because a conversation does not survive. The context is
compacted, the session ends, and the next run cannot tell a settled question
from one nobody asked. A decision that lives only in chat gets made twice, or
silently guessed.

A question the repo's own guidance already answers is not put to a person. It is
recorded as `guided`, citing the document, so the record says where the answer
came from and the next reader can check it.

`planning_mode` is one of:

- `unset` — nobody chose yet. Ask how to build the plan before you write any
  part of it.
- `together` — you ask your questions before you write the plan, and you show
  the person the draft before review.
- `draft` — you draft the plan from the code, and you ask only what you cannot
  responsibly assume.

In both modes, record each decision you make without asking as `assumed`. The
approver settles every assumption at the plan gate.

## Decisions

Number decisions `D1`, `D2`, and so on. Status is one of:

- `open` — nobody has answered. This stops the plan reaching a human.
- `answered` — a named person answered, on a date.
- `assumed` — you decided without asking, from the code and the evidence. Legal
  in either mode. The approver settles it at the plan gate.
- `guided` — the repo's own guidance answered, and `Answered by` cites where.
  Legal in either mode. Approval leaves these alone, because the team already
  owns the answer.

Silence is not an answer. Leave the decision `open` and ask again.

Until the plan is first approved, each `open` or `answered` decision counts as
one question toward `thresholds.maxArchitecturalQuestions` in the campaign
contract. A decision does not count when it has one of these fields:

- `- **Stop the line:** <name>` — a question you must ask, named as in the
  planning playbook's stop-the-line list. A person answers it, so it is never
  `assumed` or `guided`.
- `- **Raised by:** <name>` — the person decided it without being asked, for
  example to correct one of your assumptions. Mark it `answered`, with the
  same name in `Answered by`.
- `- **Reopened:** ...` — the approval command writes this when the approver
  sends a decision back.

### D1 — open — `<the question in a few words>`

- **Question:** `<what you need to know, in plain words>`
- **Why it matters:** `<what the answer changes about the plan>`
- **Options:** `<each option, what it costs, and what risk it accepts>`
- **Recommendation:** `<the option you would choose, and why>`
- **Answer:** pending
- **Answered by:** pending

### D2 — answered — `<the question in a few words>`

- **Question:** `<what you needed to know>`
- **Why it matters:** `<what the answer changed about the plan>`
- **Options:** `<the options you offered>`
- **Recommendation:** `<what you recommended>`
- **Answer:** `<what they decided, in their words>`
- **Answered by:** `<name>`, `<YYYY-MM-DD>`

### D3 — guided — `<the question in a few words>`

- **Question:** `<what you needed to know>`
- **Why it matters:** `<what the answer changes about the plan>`
- **Options:** `<the options you would have offered>`
- **Recommendation:** `<what the guidance says, and why it fits here>`
- **Answer:** `<what the guidance settled, in its words>`
- **Answered by:** `` `<guidance path>` ``, `<section or lines>`, at `<sha>`

Cite the section only when the document has one to cite. The SHA is not
optional: guidance gets rewritten, and a citation nobody can check against what
the file said at the time is not a citation.

### D4 — assumed — `<the question in a few words>`

- **Question:** `<the question you decided not to ask>`
- **Why it matters:** `<what the answer changes about the plan>`
- **Options:** `<each option, what it costs, and what risk it accepts>`
- **Recommendation:** `<what you chose, the evidence for it, and why a wrong guess is cheap enough not to ask>`
- **Answer:** `<what you decided>`
- **Answered by:** pending

### D5 — open — `<the question in a few words>`

- **Question:** `<what you need to know, in plain words>`
- **Stop the line:** browser test
- **Why it matters:** `<what the answer changes about the plan>`
- **Options:** `<each option, what it costs, and what risk it accepts>`
- **Recommendation:** `<the option you would choose, and why>`
- **Answer:** pending
- **Answered by:** pending

## Still to ask

Questions you know you owe the person but have not asked yet. Empty this before
you ask for approval.

- None.
