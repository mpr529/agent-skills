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

[Planning](planning.md#three-kinds-of-question) says what to ask. This section
says how to write a question.

Each question states:

1. what you need to know;
2. why you are asking, and what the answer changes;
3. the options, in plain words, when you have them; and
4. which one you would choose, and why.

**Keep each question to about 100 words.** Give why it matters in one line,
each option in one line with what it costs, and your recommendation with its
reason. The person must be able to answer from the message alone. Leave the
rest of the evidence in the question's `DECISIONS.md` entry, and give its ID.

Never ask someone to answer in campaign vocabulary. Translate it for them, take
their plain answer, and record the campaign term yourself.

**Ask in as few messages as you can.** Planning says which questions share a
message.

---

## The approval request

This is the most important thing you write. It is where a person decides, and
where they are most likely to approve without reading. Keep it to about 600
words, and link to `DECISIONS.md` and `REVIEW.md` for the rest. When the branch
is not on GitHub yet, give those as paths in the repo, and leave out the
commands that reach GitHub: `git fetch`, the merge, and `git push`. Use these
sections in this order, and number only the ones you include.

### What you are approving

One sentence. No campaign terms.

### What the plan will do

Three to five bullets in plain words.

### What you already decided

Start with one line: the question limit, where it came from (the repo default,
or the number set for this campaign), and how many questions counted. Then give
every `answered` decision, one line each, with the answer the person gave. A
question they have never seen does not belong here.

### What your guidance decided

One line: the ID of each `guided` decision, with the file and the rule or
section it came from, and that approving does not make these theirs, because
their team already wrote them down. For example: "Your guidance in
`docs/migrating.md` answered six decisions: D9 (rule 2), D10 (rule 7), D17
(rule 3), D18 (rule 6), D19 (rule 9), and D23 (rule 4). Approving does not make
them yours." Leave this section out when there are none.

### What approving commits you to

Say that approving makes each `assumed` decision theirs. Rank them as
[planning](planning.md#choose-what-to-ask) ranks decisions, by the cost of a
wrong guess. Give the three that would cost the most in full, in about 50 words
each: what you chose, and what must change if it is wrong. List the rest one
line each, grouped by plan section, with a link to `DECISIONS.md`.

Under the list, name the way out. If an assumption or a guided answer is wrong,
out of date, or stretched to fit this candidate, they send it back with
`--reopen`, as [How to approve](#how-to-approve) shows, rather than approving
around it.

### Changed since you saw the draft

In `together` mode, when the plan changed after the person saw the draft: at
most three bullets.

### What review found

Each finding that is still open or was overridden, one line each, then how many
were fixed. Point to what you checked by its heading, "What I checked" in the
pull request description, rather than by a link.

### How to approve

When the approver is in this conversation, ask them to approve here, and say
that you then run the approval command in their name. To send a decision back,
or to accept a finding instead of fixing it, they name it and give a reason.
Otherwise, give the commands, ready to copy, with the real branch, campaign
directory, and skill path when you know them:

```bash
git fetch origin <branch>
git switch <branch>
git merge --ff-only origin/<branch>
python3 <skill-dir>/scripts/approve_dart_to_ts_plan.py <campaign-dir> \
  --identity "Their Name"
git push

# Or, to send a decision back instead of approving:
# python3 <skill-dir>/scripts/approve_dart_to_ts_plan.py <campaign-dir> \
#   --identity "Their Name" --reopen <ID>="why it does not fit here"
# git push
```

If they want to accept a finding rather than fix it, show them the override
form, so the decision is recorded as theirs.

---

## Other human-facing text

**Pull request body.** What changed, why, how to check it, and what state the
campaign is in. Under "What I checked", give the evidence, with the exact
commands and their results. One topic per paragraph. At most six sentences per
paragraph.

**`RUN.md` §Next action.** One sentence, in plain words, naming who does what.
"Obtain named plan approval" is campaign vocabulary. "Ask Kirk to approve the
plan before TypeScript work starts" is not.

**`RUN.md` §Blockers.** Only a `blocked` campaign lists blockers: say what is
stuck and what would unstick it. Otherwise write `- None.`, and put a question
you are waiting on in §Next action.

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
recorded in `DECISIONS.md`. The writing lesson is the same either way. Today it
would offer only options 1 and 3 below, the two choices that
[Stop the line](planning.md#stop-the-line) names.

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
