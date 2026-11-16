# Talking to people

This plugin has two audiences, and they need different writing.

**The agent.** `SKILL.md`, the playbooks, and the agent files. Dense and
precise, using terms of art. Compression is a feature here. Leave it dense.

**The person directing the campaign.** Planning questions, the approval request,
pull request bodies and comments, `RUN.md` §Next action and §Blockers, and
command output. They may never have run a campaign. They will not read
`SKILL.md` before answering your question.

**Switch register whenever you address a person.** That is the whole rule.

Assume the reader knows their own codebase and knows nothing about campaigns.

---

## How to write

ASD-STE100 (Simplified Technical English) governs sentence structure and word
choice. The Google developer documentation style guide governs person, tone, and
formatting.

- One instruction per sentence. Split a sentence that tells someone to do two
  things.
- At most 20 words in an instruction, 25 in a description.
- Active voice. Imperative for instructions.
- One word for one meaning. Do not alternate between synonyms for the same idea.
- At most three words stacked as a noun. "Production-routing application-oracle
  case" is four, and it is unreadable.
- No semicolons. Write two sentences.
- Do not drop words to shorten a sentence. Ambiguity costs more than length.
- Use "you" for the reader. Name the actor otherwise.
- Define a campaign term the first time you use it in human-facing text, or
  avoid the term. [The glossary](../reference/glossary.md) has a plain
  sentence for every one.
- No "simply", "just", "obviously", or "easy". If it were easy you would not be
  asking.
- Write for people who do not speak English as a first language. Avoid idiom.

Prefer the plain word. Say "prove" rather than "source-prove", "browser test"
rather than "application oracle", and "needs your decision" rather than
`NEEDS_HUMAN`.

---

## Asking a question

[Planning](planning.md#two-kinds-of-question) defines the two kinds of
question, the question limit, and how to choose what to ask. This section says
how to write a question.

Each question states:

1. what you need to know;
2. why you are asking, and what the answer changes;
3. the options, in plain words, when you have them; and
4. which one you would choose, and why.

Never ask someone to answer in campaign vocabulary. Translate it for them, take
their plain answer, and record the campaign term yourself.

Write the question into `DECISIONS.md` before you ask it, and write the answer
in when it arrives. A question that lives only in the conversation is lost at
the next compaction, and the next session cannot tell it from one nobody asked.

**Ask in as few messages as you can.** Several interruptions in ten minutes
cost the person more than one longer reply.

- Put every basic planning question in the kickoff message, each with the
  answer you propose, so that the person can confirm all of them at once.
- Put the architectural questions in one numbered list, the highest value
  first. Say that "use your recommendation" is an answer.
- Send another message only for a question that depends on an earlier answer,
  or for a stop-the-line question that you find later.

**Do not answer a question you asked.** Recording your own guess after you
asked is the failure this format exists to prevent. A decision you choose not
to ask about is different: record it as `assumed`, with your reasons, so the
approver can see that it was yours.

---

## The approval request

This is the most important thing you write. It is where a person decides, and
where they are most likely to approve without reading. Use exactly these
sections.

### 1. What you are approving

One sentence. No campaign terms.

### 2. What the plan will do

Three to five bullets in plain words.

### 3. What you already decided

List every decision from `DECISIONS.md` with the answer the person gave. This
section confirms what they said. It is not where they meet it for the first
time. A question they have never seen does not belong in an approval request. It
belongs in a message you send when you find it.

List every `assumed` decision separately, and say plainly that approving makes
each one theirs. Put the assumptions that would cost the most if wrong first,
and give the reason for each.

### 4. What your guidance decided

List every `guided` decision with its answer and the guidance file it came
from. Leave this section out when there are none.

Say plainly that approving does not make these theirs, because they already
are: the answer came from something their team wrote down, not from you and not
from this conversation. That is the difference between this section and the
assumptions above it, and it is the reason they are not in the same list.

End the section by naming the way out. If a guided answer is wrong, out of
date, or stretched to fit this candidate, they send it back rather than
approving around it:

```bash
python3 <skill-dir>/scripts/approve_dart_to_ts_plan.py <campaign-dir> \
  --identity "Their Name" --reopen D4="why it does not fit here"
```

That returns the decision to `open` and refuses the approval, which is the
outcome they want: the question goes back to somebody who can answer it.

### 5. What I need from you

Number each remaining decision. For each one give:

- the option, in plain words;
- what it costs;
- what risk it accepts; and
- whether it can be changed later.

A decision with no stated consequence is not a decision, it is a formality.

### 6. My recommendation

Name the option you would choose and say why. You have read the code and they
have not. Withholding your view is not neutrality, it is abdication.

### 7. What I checked

The evidence, with the exact commands and their results.

### 8. What review found

Every finding from `REVIEW.md`, with how each was settled. Say plainly if
something was overridden rather than fixed.

### 9. How to approve

The exact command, ready to copy:

```bash
python3 <skill-dir>/scripts/approve_dart_to_ts_plan.py <campaign-dir> \
  --identity "Their Name"
```

If they want to accept a finding rather than fix it, show them the override
form, so the decision is recorded as theirs.

---

## Other human-facing text

**Pull request body.** What changed, why, how to check it, and what state the
campaign is in. One topic per paragraph. At most six sentences per paragraph.

**`RUN.md` §Next action.** One sentence, in plain words, naming who does what.
"Obtain named plan approval" is campaign vocabulary. "Ask Kirk to approve the
plan before TypeScript work starts" is not.

**`RUN.md` §Blockers.** Say what is stuck and what would unstick it.

**Status.** Do not report a terminal token as though it were a sentence. Say
what happened and what you need.

| Token | Say |
|---|---|
| `PROGRESSED` | what moved forward, and what is next |
| `NEEDS_HUMAN` | what decision you need, and from whom |
| `BLOCKED` | what is stuck, and what would unstick it |
| `COMPLETE` | what is finished, and what happens to it now |

**Command output.** Say what is wrong, name the file and the field, and give the
action. Not "invalid RUN.md frontmatter", but:

```text
RUN.md is missing the "branch" field. Add the branch this campaign runs on,
for example: branch: integration/dart-to-ts/accessibility-tags
```

---

## An example

This was posted on a real campaign, as part of an approval request. Under the
current format it is a planning question, asked when the agent found the gap and
recorded in `DECISIONS.md`. The writing lesson is the same either way.

The original:

> **Application-oracle decision** — no existing `dart_functional` Puppeteer/CI
> case exercises alt-text or decorative editing through the production
> object-properties or table-properties panels. Choose the
> application-acceptance approach before approval: (a) author one in-scope
> production-routing Puppeteer case and freeze it in `MIGRATION.md`; or ...
>
> To approve: resolve the decision, then set `plan_status: approved`,
> `plan_revision: 1`, and a real identity/date in `MIGRATION.md`.

The decision is real and worth surfacing. Everything else is wrong. It uses
eight undefined terms in three sentences. It states no consequence for any
option. It offers no recommendation. It ends by asking a person to hand-edit
three coordinated YAML fields.

Written for the reader:

> **I need one decision from you: how we prove the panels still work.**
>
> No browser test covers editing alt text through the object properties or
> table properties panels today. I checked, and the only matches are unrelated.
> So we have to decide what counts as proof before I start.
>
> 1. **Write one browser test** that edits alt text through the real panel.
>    Costs about a day. Gives the strongest proof. Can be done later, but then
>    we ship without it.
> 2. **Run the flow by hand** and record it. Costs an hour. Proof is real but
>    not repeatable, so it will not catch a future regression.
> 3. **Rely on the unit tests** we already have. Costs nothing. Accepts the risk
>    that both versions could run at once, or the panel could stop showing the
>    form, without any test noticing.
>
> **I recommend option 1.** This feature is only reachable through those two
> panels, so a unit test cannot see the failure that would matter most.
>
> What I checked: `dart run dart_dev test` in `subpackages/accessibility_tags`
> passes 24 tests. The eight consumer tests in `document_module` pass.
>
> What review found: three issues, all fixed. One was that the plan compared
> changes against the wrong branch.
>
> To approve, run:
>
> ```bash
> python3 <skill-dir>/scripts/approve_dart_to_ts_plan.py \
>   .agents/work/items/dart-to-typescript/accessibility-tags \
>   --identity "Your Name"
> ```
