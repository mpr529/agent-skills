# Setup mechanics

Read at [step 1](../SKILL.md#1-set-up-once-for-every-aspect). This is the **commands and
field lists** for the setup the orchestrator does once on behalf of every aspect --
scope, the head sha, the ticket, the documented testing steps, the conversation, and the
QA-in-progress label.

**Everything here is settled once and handed down in [the brief](../SKILL.md#the-brief).**
An aspect that re-derives any of it has undone the point of the design.

## 1a. What is under review

**Fetch the PR once, into a file, and read every field off that file.** Setup needs eight
different slices of the same object -- the scope, the head sha, the check states, the size,
the ticket key, the labels, the author, the conversation -- and asking GitHub eight times
both spends eight round-trips and puts eight overlapping copies of the same JSON in front of
you. One fetch, then `jq`.

**Every working file of the pass lives in one directory that only this session owns.** Several
guided reviews can run at once -- on different PRs, or on the *same* PR from the same repo --
and a fixed path directly under `/tmp` (a `pr.json`, a `review-body.md`) is shared by all of them: one
session's fetch, diff or draft review body silently replaces another's, and the second session
then posts the first one's text. Make the directory **before the first write**, and never name a
temp file outside it:

```bash
REVIEW_DIR=$(mktemp -d "${TMPDIR:-/tmp}/guided-review-<n>.XXXXXXXX")   # unique per session, mode 700
echo "$REVIEW_DIR"
```

- **`mktemp -d` is the uniqueness.** Do not build the name from the PR number or the head sha:
  two sessions on the same PR at the same head would pick the same directory, which is the
  collision this exists to prevent. `<n>` is only there so a human listing `$TMPDIR` can tell
  the directories apart.
- **Shell state may not survive between commands, so the path does not live in a variable.**
  Print it once, keep the absolute path in your notes, and write it **literally** (or
  re-assign `REVIEW_DIR=<that path>` at the top of each command) everywhere these files say
  `$REVIEW_DIR`. Put it in the plan-phase brief only for a worker that reads these files --
  none does today.
- **Never adopt a directory you did not create.** If the path is lost (a compacted context, a
  resumed session), make a new directory and re-run the fetch -- it is one call -- rather than
  guessing from `ls "${TMPDIR:-/tmp}"/guided-review-*`, which also lists every *other*
  running session's files.
- It is removed at [the close](workflow.md#closing-message), after the pass trees, and by
  **any pass that ends without posting** -- an abort, or a re-review exit that never reads
  `workflow.md` -- trees first if any were made. [The checklist below](#ending-the-pass-one-checklist-for-the-close-and-every-abort)
  is the one place that says how.

### Ending the pass: one checklist for the close and every abort

**Every end of the pass runs this list, in this order**: the close after posting, a stop at
the setup gate, an invoker's abort, a failed `verify`, a no-post stop in
[auto mode](auto-mode.md), and a re-review exit that never reads `workflow.md`. These duties
used to be spread across four files, and the one nobody saw go missing was the one nothing
fails on: a worktree left registered under `$REVIEW_DIR/trees`, which the next pass on the
same head then trips over.

1. **Stop what is running.** `TaskStop` every aspect still in flight, and say what the pass
   cost.
2. **Take back what was posted ahead of the review.** The in-flight comment: retract or
   delete it when no review posted, edit it into a pointer when one did
   ([the rule](../SKILL.md#post-the-in-progress-comment)). The QA-in-progress label, if this pass
   added it: [take it off](#the-qa-in-progress-label). At the close, step 7 has already done
   both; on an abort, do them here.
3. **Remove the trees, if a QA worker ran** -- every command names the repository, because
   a shell that lost its working directory would otherwise run it against whatever repository
   it landed in, and **prune and verify**, because `remove` failing on one path is quiet:

   ```bash
   REVIEW_DIR=<the path printed above>; REPO=<the repo the trees were added to>
   # `git -C ""` does not fail -- it runs in whatever repository the shell is in, which is the
   # case `-C` exists to prevent. Stop before touching a worktree if REPO is empty.
   : "${REPO:?REPO is not set; do not run any worktree command}"
   PASS_TREES="$REVIEW_DIR/trees"
   for t in reviewed base; do git -C "$REPO" worktree remove --force "$PASS_TREES/$t"; done
   git -C "$REPO" worktree prune
   # an `if`, so a clean list exits 0 (a bare `grep` exits 1 when nothing matches)
   if git -C "$REPO" worktree list | grep -q -F "$(basename "$REVIEW_DIR")"; then
     echo "STILL REGISTERED: do not remove the directory yet; say so in the closing message"
   fi
   ```

   A `remove` that errors because the tree is already gone is fine; the `prune` and the `list`
   are what count. Anything still listed is reported, never ignored. **Match on the directory's
   name, not its full path**: git prints the resolved path, and on macOS `/var` is
   `/private/var`, so a full-path match reports a clean list over a registered worktree.
4. **Remove the directory, guarded** -- only after the trees are gone, because they live inside
   it. Wherever these files say `rm -rf "$REVIEW_DIR"` this is the command, so that a lost or
   empty `$REVIEW_DIR` removes nothing instead of whatever a half-built path points at:

   ```bash
   REVIEW_DIR=<the path printed above>; REPO=<the repo the trees were added to>
   # The directory holds the trees' checkouts. Deleting it while git still lists one leaves a
   # registered worktree pointing at nothing -- the failure this list exists to stop -- so
   # step 3's verify is checked again here, and a tree still listed removes nothing.
   if git -C "${REPO:?REPO is not set}" worktree list | grep -q -F "$(basename "$REVIEW_DIR")"; then
     echo "STOP: a pass tree is still registered; removing nothing. Say so in the closing message" >&2
   else
     case "$REVIEW_DIR" in
       /?*/guided-review-*) [ -d "$REVIEW_DIR" ] && rm -rf "$REVIEW_DIR" && echo "removed $REVIEW_DIR" ;;
       *) echo "STOP: REVIEW_DIR='$REVIEW_DIR' is not a pass directory; removing nothing" >&2 ;;
     esac
   fi
   ```

   **A tree still registered is reported and left, never deleted around**: the directory stays
   until the invoker or a later pass can `git worktree remove` it.
5. **Say what happened**, in the closing message or the abort's last line: what was stopped,
   taken back and removed -- and anything left behind, with its path.

Then the fetch:

```bash
gh pr view <n> --json number,title,body,author,baseRefName,baseRefOid,headRefName,headRefOid,additions,deletions,files,reviews,statusCheckRollup,labels,comments,state,mergedAt \
  > $REVIEW_DIR/pr.json
```

**`baseRefOid` needs `gh` 2.63.0 or newer** (added November 2024). An older `gh` fails the whole
fetch with `Unknown JSON field` and never writes `pr.json`, so every later step would run
with an empty `$BASE`. On one, drop `baseRefOid` from the field list and take the base from the
API instead -- `BASE=$(gh api repos/{owner}/{repo}/pulls/<n> --jq .base.sha)`, the same commit
(`baseRefOid` and `.base.sha` matched on five PRs, merged and stacked ones included), at the
cost of the second call the one-fetch rule avoids.

**Do not read `$REVIEW_DIR/pr.json` whole.** It carries every changed file and every review body;
the `jq` reads below are the point of writing it to a file rather than to the transcript.

```bash
jq '{title, author: .author.login, base: .baseRefName, head: .headRefName}' $REVIEW_DIR/pr.json
jq -r '.body' $REVIEW_DIR/pr.json
```

For a working diff instead of a PR: `git diff <base>...HEAD`, and **confirm the base
branch with the invoker if it is not obviously `master`/`main`.**

### Reading the check states

The fetch already returned `statusCheckRollup`, and **this is the only place in the pass that
reads it.** The classification goes in the brief, so no aspect needs to ask again.

```bash
# failures only — a large repo can carry 90 checks. The rollup mixes two shapes:
# a CheckRun has `name`/`conclusion`/`detailsUrl`, a legacy commit status
# (StatusContext) has `context`/`state`/`targetUrl`. Normalise both before matching.
jq '.statusCheckRollup[]
  | {name: (.name // .context),
     conclusion: ((.conclusion | select(. != null and . != "")) // .state // "PENDING"),
     url: (.detailsUrl // .targetUrl)}
  | select(.conclusion | IN("FAILURE","ERROR","TIMED_OUT","CANCELLED","STARTUP_FAILURE","ACTION_REQUIRED"))' $REVIEW_DIR/pr.json

# the full list, to see whether a suite that should have run did
jq '.statusCheckRollup[]
  | {name: (.name // .context),
     conclusion: ((.conclusion | select(. != null and . != "")) // .state // "PENDING")}' $REVIEW_DIR/pr.json
```

> [!WARNING]
> **Do not read a red build as `conclusion != "SUCCESS"`.** `SKIPPED` and `NEUTRAL` are
> normal, and `conclusion` is **null** while a check is still running -- so the naive filter
> reports a green PR as failing. One real PR measured 71 `SUCCESS`, 16 `SKIPPED`, 1 `NEUTRAL`,
> 5 still pending, and zero actual failures. Match the failure states explicitly, as above.
> Getting this wrong tells an author their build is broken when it is not.
>
> **The opposite error is just as quiet.** A failed legacy commit status has `state` and no
> `conclusion`, so a filter that reads only `conclusion` files it as pending and the red build
> never reaches the brief. Read both fields, and count `ERROR` (a status) and `ACTION_REQUIRED`
> (a check waiting on a person) as red alongside `FAILURE`.

`gh pr checks` also exits non-zero when checks fail or are pending, so a non-zero exit is not
a command error.

**Two things go in the brief, not one:** the states themselves, and **a classification for
every red one** -- caused by this change, pre-existing, or no result at all. Rules in
[`ci-reds.md`](ci-reds.md), read here when anything is red. A `SKIPPED` job on a path the diff
touched is worth carrying over too: it usually means a path filter excludes the changed files,
which is a finding rather than a non-event.

**Record the head sha before reading anything:**

```bash
REVIEWED=$(jq -r .headRefOid $REVIEW_DIR/pr.json)

# the diff's other end. The base *branch* keeps moving -- so take the sha the PR
# is actually against, once, from the same fetch as the head.
BASE=$(jq -r .baseRefOid $REVIEW_DIR/pr.json)
# Shell variables do not survive between commands, so write them down once -- but only
# with a real BASE. A bad one writes nothing, so a later `. state.env` fails loudly instead
# of running range-diff and merge-base against an empty base.
if [[ "$BASE" =~ ^[0-9a-f]{40}$ ]]; then
  printf 'REVIEWED=%s\nBASE=%s\n' "$REVIEWED" "$BASE" > "$REVIEW_DIR/state.env"
else
  echo "STOP: BASE is '$BASE', not a sha -- see the gh version note above. Setup ends here." >&2
fi
```

**Every later command that uses `$REVIEWED` or `$BASE` begins by sourcing that file**
(`REVIEW_DIR=<the path>; . "$REVIEW_DIR/state.env"`). **The claim-comment recipes and an
aspect's pinned reads add `: "${REVIEWED:?}"` after it** (`: "${BASE:?}"` where `$BASE` is
used) -- those are the commands where an empty value is silent, and `assemble` already rejects
an empty `--commit-id` on its own. An unset `$REVIEWED` does not fail on
its own: `"${REVIEWED}:path"` becomes `:path`, the index of whatever checkout the shell is in,
and the claim comment posts publicly as "Reviewing now at  —". Add `ME`, `REPO`, `CLAIM_ID`
and `PASS_TREES` to `state.env` as they are set, **appending with `>>`** (`>` would replace
the file and drop `REVIEWED` and `BASE`). The file lives in `$REVIEW_DIR`,
so [the checklist below](#ending-the-pass-one-checklist-for-the-close-and-every-abort) removes
it with the rest.

**`$BASE` and `$REVIEWED` are what make the diff reproducible.** Every
[anchor check](workflow.md#verify-every-inline-anchor-before-the-walk) diffs
`$BASE...<pin>` through the compare API rather than `gh pr diff`, which takes no revision
argument and always returns the live head -- on a PR the author pushes to mid-pass that is
a different tree from the one the aspects read. Both ends come off the one fetch, with no
second call to race it, and that is the reason the anchor check can call its input pinned.

**The sha comes from the same fetch as everything else, and that is deliberate** -- a sha
read by a second call can be a commit later than the object the rest of setup was derived
from, which is the moved-head problem introduced by the reading rather than found by it.
Everything downstream depends on it. Every aspect is dispatched against this commit,
anchors validate against it, QA's evidence is *about* it, and the posted review is
pinned to it. Capture it now rather than at submit time: a sha read at the end records
where the PR ended up, not what was reviewed. **A test result that cannot be tied to a
stated commit is worth very little**, which is why this is the first command and not a
convenience.

**Read the PR description first. The stated intent is the standard every aspect reviews
against** -- code that works but does not do what the PR claims is a finding, and code
that looks odd but is explained in the description is not. For QA the same text is
closer to a specification than to context.

**A description that does not state the intent leaves the pass without that standard**, so
you derive one from the diff and every aspect reviews against your derivation instead.
That is [a thin input](#1d-thin-inputs-are-derived-around-and-then-said-out-loud), not a
non-event: it has to reach the brief, so no aspect mistakes it for a specification, and it
has to reach the author.

**Capture the invoker's GitHub login once** — every stamped post reuses it:

```bash
ME=$(gh api user --jq .login)
```

### Watermark identity

Record a **watermark identity** in [the brief](../SKILL.md#the-brief). **Three values are
always present, on every comment, so every run's footer reads the same way:**

| Field | Flag | What it is | Where you get it |
|---|---|---|---|
| **Harness** | `--tool` | The product running you: `Claude Code`, `Cursor`, `Codex CLI`, … | Your own runtime; it is not something to look up |
| **Model** | `--model` | The model's display name: `Opus 5.5`, `Sonnet 5.5`, … | Your own model identity, as the runtime states it. **Cursor with selection Auto:** `Cursor (Auto)` |
| **Skill** | `--skill` | `guided-review` | Fixed |

Plus `github_user=$ME` (hidden JSON only) and one optional field, `--model-selection`, for a
harness that picks the model for you (Cursor's `Auto`).

**When the harness is Cursor and the selection is Auto, the model name is `Cursor (Auto)`.**
Record `--tool Cursor`, `--model-selection Auto`, and `--model "Cursor (Auto)"`. Do not ask
which model answered this turn, and do not substitute that turn's model name. Auto routes
per request, so the watermark names the selection. This is a prescribed value, in guided
mode and in [auto mode](auto-mode.md), and it is not a setup question.

**Any other value you cannot read off the runtime is asked for, not omitted and not guessed.**
Ask the invoker once, in the same stop as the rest of setup, and record the answer. In
auto mode nobody is there to ask: record the literal `unknown`. That is a stated gap rather
than a silent one, and it is the only fallback besides the Cursor Auto name above. The
payload utility refuses to stamp without all of `tool`, `model`, and `skill` -- so a field
you skipped fails the post instead of changing the footer.

Stamping is payload shape, not a substantive edit to approved text. Every state of the same
in-progress comment id gets a fresh watermark when its body is replaced; never skip stamping
because the prose was already approved at an earlier gate.

```bash
WATERMARK_ARGS=(--github-user "$ME" --skill guided-review \
  --tool "<harness>" --model "<model>")
# Both are required. Add --model-selection "<Auto|...>" only when the harness picks the model.
# Cursor with selection Auto, use this and do not ask:
#   --tool Cursor --model-selection Auto --model "Cursor (Auto)"

GUIDED_REVIEW_DIR=/absolute/path/to/the/loaded/guided-review   # holds SKILL.md and scripts/
PAYLOAD_TOOL="$GUIDED_REVIEW_DIR/scripts/review_payload.py"
```

`GUIDED_REVIEW_DIR` is the directory that holds *this exact loaded copy* of the skill — the
same path named in [`posting-to-github.md`](posting-to-github.md#the-payload-tool).

**Setup captures identity only.** Executable stamp-then-post recipes for the in-progress
claim (step 2) lives in [`SKILL.md`](../SKILL.md); Gate 1 posts nothing.
[`posting-to-github.md`](posting-to-github.md) is read at step 7 and is the full mechanical
reference then — earlier timeline writes do not wait for it.

**Check the author against the invoker** (`$ME` against the PR's `author.login`). If they
match this is a self-review, which changes two things mechanically: the event must be
`COMMENT`, and the sign-off markers are suppressed or conditional per
[posting.md](posting.md#who-can-grant-which-sign-off). It does not change what the aspects
look for.

**Check whether the invoker has reviewed this PR before.** The same fetch tells you -- but
*a guided-review of theirs*, not just any review: a reply typed in the GitHub UI, a
hand-written approval and an unsubmitted `PENDING` draft are all "a review by them" and none
is a prior pass. A pass leaves the `guided-review` watermark or the leading Sign-offs table.

```bash
jq --arg me "$ME" '[.reviews[] | select(.author.login==$me and .state != "PENDING"
    and ((.body // "") | test("\"skill\": ?\"guided-review\"|\\| *Aspect *\\| *Status *\\|")))]
  | last | {submittedAt, sha: .commit.oid}' $REVIEW_DIR/pr.json
```

An object whose values are all `null` means none -- a first pass. Otherwise this is a re-review: go to
[`re-review.md`](re-review.md#classify-the-change-before-dispatching-anything) **now**,
before reading the ticket or the diff. It is an early exit, and everything after this
point is wasted work when it fires.

**On a working diff there is nothing to post to.** [Gate 2](gates.md#6-gate-2-walk-the-merged-slate)
*is* the deliverable: walk the findings in the conversation in the shape they would have
on a PR. Nothing posts, so the disclosure suffix and the curation attestation do not
apply.

### If the change is too large to review properly

Say so at [the setup stop](../SKILL.md#setup-ends-with-a-stop-not-with-a-dispatch), and
agree on scope before dispatching anything.

```bash
jq '{files: (.files|length), additions, deletions}' $REVIEW_DIR/pr.json
```

**This bites sooner with QA in the aspect set than without it.** Testing is slower than
reading -- a diff someone could review in an hour can hold two days of cases -- so the
size that is fine for a code-review-only pass may not be fine for a three-aspect one.
Offer a split and let the invoker choose: highest-risk paths first, the acceptance
criteria only, or one pass per subsystem.

Then **record the scope actually covered in the visible verdict line**, and again in the
footer. Silently sampling behind a footer that implies completeness is the one failure
here that damages trust in every future review. QA's `not run` rows do much of this
automatically, which is one more reason to keep them.

## 1b. The ticket

**Always find and read it before the diff.** It carries the acceptance criteria, the
customer impact, and the constraints the PR description assumes rather than restates --
which is what separates *"this code is wrong"* from *"this code does not solve the stated
problem."*

**For QA it is close to a test plan rather than context.** Acceptance criteria are
pass/fail claims someone already wrote down, and they belong in the matrix nearly
verbatim.

Find the key (`[A-Z]+-\d+`), in rough order of reliability:

```bash
jq -r '.title, .body, .headRefName' $REVIEW_DIR/pr.json
git log <base>..HEAD --format='%s%n%b'
```

Branch names in this team are often `LK-15361-short-description`, so the branch alone is
usually enough.

Then fetch it with **Atlassian MCP**. Use `jira_get_current_user`,
`jira_batch_get_issues`, and `jira_get_comments` (discover the live schemas first). A
failed browse-URL fetch (Okta login wall) is not Jira access and is not a reason to skip
MCP. If MCP is unavailable or fails, ask the invoker to paste the ticket, or to confirm
proceeding without it.

Read the summary, description, acceptance criteria, **and the comments**; comments
frequently hold the scoping decision that explains an otherwise-surprising choice in the
diff, or why a criterion is not covered. Fetch comments with MCP `jira_get_comments`.

| Situation | Do |
|---|---|
| No key anywhere | Proceed on the PR description alone, and say so in the footer's `Context:` line -- [1d](#1d-thin-inputs-are-derived-around-and-then-said-out-loud). Worth knowing that the pass rests entirely on the diff and the description |
| Key found, MCP unavailable or failed | Ask the invoker to paste it, or to confirm proceeding without it. Do not silently skip it -- QA would be testing against half a spec. Do not ask to paste solely because WebFetch hit Okta |
| Ticket has no acceptance criteria | Common. Derive cases from the description and the diff, and note it at the setup stop **and in the footer** -- [1d](#1d-thin-inputs-are-derived-around-and-then-said-out-loud). Not a review comment |
| Ticket contradicts the PR | A finding worth raising -- ask which is authoritative rather than assuming the ticket is |
| A criterion is out of the PR's scope | Do not test it and do not report it as a gap. A multi-PR ticket is normal |
| Linked epic or related tickets | Skim only if the PR's scope is unclear without them. Do not read the whole epic tree |

**Pull context and cases out of the ticket, not content for the review.** Do not quote
ticket text into comments beyond a short reference like `per LK-15361`; GitHub and Jira
have different audiences.

## 1c. The documented testing steps -- in both places, then distrust them

Only needed when QA is in the aspect set. Someone has usually written down how they
tested this, and **where varies by team and by developer, so look in both:**

- **The PR description** -- a "Testing" or "How I tested this" section
- **The ticket** -- a testing or QA section, a test plan, or acceptance criteria written
  as steps
- **Comments on either**, which frequently supersede the original text: *"also regression
  tested the pivot path"* posted after the description was written
- Linked test plan docs, if the ticket points at one

**Do not prescribe which location was correct**, and do not raise the choice as a
finding. Both are normal. The only thing worth noting is if the two disagree about what
was tested -- then ask which is current.

Every stated step goes into the brief as **a claim to check, not as coverage delivered.**
The QA aspect does the checking; setup's job is to hand over the list and where each item
came from. Set the matrix's `From` column to the source -- `PR` or the ticket key -- so
the author can see which record was being worked from.

**If neither place carries any**, the matrix comes entirely from the acceptance criteria
and the diff. Say that in `From` rather than naming a record that carried nothing, and
report it as [a thin input](#1d-thin-inputs-are-derived-around-and-then-said-out-loud).

> [!IMPORTANT]
> **Their list is the floor, not the ceiling.** Whatever they documented, the value is in
> the cases they did not think of. A matrix that is exactly what was already written down
> has added nothing they could not have written themselves.

## 1d. Thin inputs are derived around, and then said out loud

Every rule above derives what an input did not carry and carries on -- which is right,
because refusing to review a thinly-described PR helps nobody. **What is wrong is deriving
it silently.** The author never finds out, so the next reviewer derives the same thing from
scratch and the round after that pays for it again. It was a minute's work for the author
before they opened the PR and it is expensive for everyone afterwards.

**The bar is what you actually had to do**, not a judgment about the effort the author put
in:

| Input | Thin when | Settled at |
|---|---|---|
| **PR description** | It does not state the intent -- you had to read the diff to work out what the change is for. Length is not the test: a one-line description that states the intent is fine | [1a](#1a-what-is-under-review) |
| **Ticket** | No key found anywhere, or a key whose ticket has no acceptance criteria | [1b](#1b-the-ticket) |
| **Documented testing steps** | Neither place carries any, **and QA is in the aspect set** -- without QA the pass never needed them and has nothing to report | [1c](#1c-the-documented-testing-steps----in-both-places-then-distrust-them) |

**None of these is a finding and none of them carries a severity.** All three are common,
none is a defect in the change, and a 🔵 apiece would spend the author's attention on the
thing they can least act on now. It states what the review rested on, so it travels with
the rest of the provenance.

### Only one of the two channels reaches the author

Which is the whole reason this is not left at the setup stop:

| Mode | Channel |
|---|---|
| **Self-review** -- the invoker is the author | [The setup stop](../SKILL.md#setup-ends-with-a-stop-not-with-a-dispatch), and **say it is still fixable**: a description written now costs them a minute and saves every reviewer the derivation. Nothing needs to post, and on your own change the pass [usually posts nothing at all](posting.md#on-your-own-change-default-to-not-posting) |
| **Third-party** -- the invoker is a reviewer | The setup stop reaches the invoker, who is not the person who can fix it. So it rides out on the posted review instead, in [the footer's `Context:` line](posting.md#the-context-line-carries-what-the-review-did-not-have-as-well-as-what-it-did) -- once, folded, no severity, no ask |

**Carry the list from here to step 7**, and report it in
[the closing message](workflow.md#closing-message) either way, **including when there was
nothing to report.** Nothing between setup and posting re-derives this and nothing
downstream fails when it is dropped, so an omitted line and a skipped check read
identically.

## The QA-in-progress label

Settled here, once, and handed down. The aspect does not touch it.

```bash
jq -r '.labels[].name' $REVIEW_DIR/pr.json

# does this repo use a QA-in-progress label at all? text varies, so match loosely
gh label list --limit 200 --json name --jq '.[].name
  | select(test("qa";"i")) | select(test("progress|working|wip|in.flight";"i"))'

# who applied it, and when -- the labels list alone cannot tell you
gh api repos/{owner}/{repo}/issues/<n>/timeline --paginate \
  --jq '.[] | select(.event=="labeled") | {label: .label.name, who: .actor.login, when: .created_at}'
```

The usual form is a label like **`Working on QA+1`** -- the exact text in
`Workiva/cerebral` -- but it varies by repo including in punctuation and spacing, and
plenty of repos have none. **Read the repo's actual label list and use the string it
gives you verbatim.**

**Someone else's label on the PR does not mean a QA is in flight.** It comes off only when
its applier or the invoker decides, so it is equally likely to be a *finished* round's
signature -- deliberately left on to record who QA'd this PR. The two are
indistinguishable on the labels list and call for opposite actions, so **cross-check the
posted reviews by whoever applied it** before deciding anything. A label this pass added
is neither: it records nothing and [comes off at step 7](#the-qa-in-progress-label).

| What you find | What to put to the invoker |
|---|---|
| **Label on, and its applier has already posted a QA review** | Not in flight -- their signature on a finished round. If another is needed, **they are the cheapest person to do it**: they hold the matrix and the reasoning. Say who, and ask whether to hand it back. Do not remove their label |
| Label applied by someone else recently, no QA review yet | Say who and when, and ask. Duplicating is sometimes deliberate, usually an accident worth avoiding |
| Label applied weeks ago, no activity since | Say how stale. Probably abandoned and proceeding is right, but it is their call and their colleague's label |
| **Label applied by the invoker themselves** | Not someone else -- they are resuming. Note it, do not ask, do not re-add it. If a review of theirs is posted, this is a re-review |
| A QA review posted by someone else with no label | No conflict, but read it and scope the matrix to what they did not cover |
| **Self-review -- invoker is the author** | **Do not add the label.** The in-progress comment is the claim. The label is a merge-facing "QA is in flight" signal, and a self-review cannot grant `QA +1`; putting it on the author's PR looks like a second reviewer is covering the requirement |
| No label and no signal (someone else's PR) | Proceed, and claim it |

**Claiming it:** if the repo has such a label **and this is not a self-review**, add it at
dispatch alongside
[the in-progress comment](../SKILL.md#post-the-in-progress-comment) -- a claim that arrives
once the work is done has protected nobody.

**Skip the add on a self-review.** Invoker matched `author.login` in [1a](#1a-what-is-under-review).
The comment still goes out; the label does not. A second person picking the PR up still sees
the in-progress comment.

```bash
# skip this add on a self-review -- the in-progress comment is the claim
gh pr edit <n> --add-label 'Working on QA+1'      # the repo's exact label text, verbatim
```

> [!IMPORTANT]
> **[Auto mode](../SKILL.md#explicit-auto-mode-activation) never runs that command, and never removes a label either.**
> Both are writes outside its one-review boundary. Read the label state into the brief as
> ordinary context -- it still tells the aspects whether someone else holds the QA round --
> and leave the PR's labels exactly as found
> ([`auto-mode.md`](auto-mode.md#setup-and-aspect-selection)).

**Releasing it is automatic and is not asked.** Step 7 removes the label once the pass has
finished with it -- after the review posts, or when the invoker chose not to post -- because
a label left standing after the work ends is a false "QA is in flight" on a merge-facing
signal, and the invoker has nothing to decide: the pass added it for the pass.

```bash
# only a label this pass added, or one the invoker applied themselves and is resuming
gh pr edit <n> --remove-label 'Working on QA+1'   # the exact string the add used
```

- **Only a label the pass added, or the invoker applied.** Someone else's label is never
  removed, whatever state their round is in -- it is their signature and their colleague's
  claim.
- **Not on a self-review**, because none was added. **Not under auto mode**, which never
  wrote one.
- **Not while any QA row is still outstanding to be posted.** A review that
  [holds QA out](posting.md#posting-only-part-of-the-pass) leaves QA in flight, so the label
  stays until QA's own posting moment.
- **A failed removal is reported, not retried around.** Say it in the closing message so
  the invoker can take it off by hand.

- **Only ever apply a label that already exists in the repo.** If the loose match finds
  nothing, the repo does not use one -- **do not create it.** Adding a label is a
  repo-wide change affecting every future PR. If the add fails, report that rather than
  creating the label to make it succeed.
- **`--add-label` only.** Never `gh pr edit --body` or `--title` on someone else's PR; it
  is the same command and a very different action.
- **If the match is ambiguous**, show the candidates and let the invoker pick. One line.
- **If someone else's label is on and the invoker proceeds anyway**, their label is not
  yours to repoint -- the claim is made in words instead, by the in-progress comment.
- **Removing it is automatic, for a label the pass added** -- see
  [releasing it](#the-qa-in-progress-label). The record of *who* QA'd this PR is the
  posted QA review, which names its author; the label never was the only copy.

## 2. The existing conversation

**Read the whole conversation before the diff.** It is the cheapest context available and
the fastest way to avoid the most irritating kind of comment: one that was already
answered on the page it is being posted to.

Three sources, because each holds what the others do not:

```bash
# 1. timeline comments — where authors explain themselves and bots report
jq '.comments[] | {user: .author.login, body, edited: .includesCreatedEdit}' $REVIEW_DIR/pr.json

# 2. inline threads — the GraphQL query below; REST has no thread state
# 3. review verdicts and summary bodies — already in the fetch
jq '.reviews[] | {user: .author.login, state, body}' $REVIEW_DIR/pr.json
```

**Do not read the review bodies to work out what is already signed off.**
[`scan-pr`](../SKILL.md#work-out-which-aspects-are-already-signed-off) reads the same file and
reports every grant with its granter, commit and staleness, plus the near-misses that read
as grants and are not:

```bash
python3 "$PAYLOAD_TOOL" scan-pr --pr $REVIEW_DIR/pr.json
```

**The fetch carries each review's commit too, as `.commit.oid`** -- so a quick look at what
your last review covered is another `jq`, not a call. **The
[re-review recovery](re-review.md#first-find-the-commit-you-last-reviewed-at) still uses the
REST endpoint**, because that one is load-bearing for the ratchet and its `--paginate` is
what guarantees the *last* review overall rather than the last one gh happened to return.

> [!NOTE]
> **On a re-review, do not pull every prior body in full.** By round four that is four of your
> own superseded reviews, each carrying a folded evidence table and a dismissed block -- and
> the one body you actually need whole is fetched separately anyway, by
> [the prior-table recovery](re-review.md#reading-a-prior-table-that-predates-per-row-provenance).
> It is the only cost in this skill that grows with round number.
>
> ```bash
> # older reviews: enough to read the Sign-offs table or legacy verdict line and scan for markers
> jq '.reviews[] | {user: .author.login, state, body: .body[0:400]}' $REVIEW_DIR/pr.json
> ```
>
> **Truncate in the `jq`, not after reading.** The fetch already holds every body in the
> file; what this rule bounds is how much of them reaches the transcript, and a prefix taken
> after the fact has already cost what it was meant to save.
>
> **Take the full body for two cases only:** the latest review of each *other* author, and your
> own latest. Both rules that read these bodies -- reading someone else's dismissed block, and
> adopting an existing identifier -- concern other authors and the current round, so the
> carve-out preserves them.
>
> **Keep the prefix generous rather than tight.** New reviews carry sign-offs in the leading Sign-offs table; the prefix still has to reach legacy bodies where markers lived on verdict lines or in short approval-only summaries — including [the `+10` and `+1 security` traps](../SKILL.md#work-out-which-aspects-are-already-signed-off) — and a truncated marker read as absent is the failure this whole area guards against.

> [!NOTE]
> Human reviews written entirely as inline comments have an **empty** `body`, so a review
> with nothing in it is normal, not a rubber stamp. Judge by `state` (`APPROVED`,
> `CHANGES_REQUESTED`, `COMMENTED`) and by the threads, never by whether the body has
> text.

### Reading review threads

`isResolved` exists only in GraphQL, so REST cannot answer the question the brief needs
answered -- which threads are the invoker's, and which are settled.

```bash
gh api graphql --paginate -F owner='{owner}' -F repo='{repo}' -F number=<n> -f query='
query($owner:String!, $repo:String!, $number:Int!, $endCursor:String) {
  repository(owner:$owner, name:$repo) {
    pullRequest(number:$number) {
      reviewThreads(first:100, after:$endCursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id
          isResolved
          isOutdated
          path
          line
          originalLine
          resolvedBy { login }
          comments(first:20) { totalCount nodes { author { login __typename } viewerDidAuthor body } }
        }
      }
    }
  }
}' --jq '.data.repository.pullRequest.reviewThreads.nodes[]
         | {id, isResolved, isOutdated, path,
            at: (.line // .originalLine),
            mine: .comments.nodes[0].viewerDidAuthor,
            authorLogin: .comments.nodes[0].author.login,
            authorType: .comments.nodes[0].author.__typename,
            resolvedBy: .resolvedBy.login,
            first: .comments.nodes[0].body[0:100],
            replies: .comments.totalCount,
            truncated: (.comments.totalCount > (.comments.nodes | length))}'
```

Six things about it, all verified against a live PR:

- **`--paginate` with `$endCursor` and `pageInfo` is what makes it every thread.** Without
  them the query stops at the first 100 threads and a long-lived PR silently loses the
  rest -- including the invoker's own, which is the set the thread actions act on. The
  `--jq` runs once per page. **`comments(first:20)` is still a cap per thread**: when
  `truncated` is true, the replies past the twentieth were not read, so say so rather than
  triaging that thread as if you had seen all of it.

- `-F` sends a typed value (`number` must be an Int), `-f` sends a string. Mixing them up
  yields a confusing GraphQL type error.
- The `id` is the **thread** node ID (`PRRT_kwDOAdfXYs6UhOuv`) -- what the resolve and
  unresolve mutations take. Not the comment ID, and not the numeric REST id.
- **`line` is `null` whenever `isOutdated` is true.** Fall back to `originalLine`
  (`.line // .originalLine`) or every outdated thread reports as having no location.
- `viewerDidAuthor` on the first comment identifies the threads that are the invoker's to
  act on -- more reliable than string-matching `author.login`.
- **`authorType` settles bot-ness** (`Bot` vs human) when positioning against an existing
  thread, except that no author and a `btr-*` login are never human; the [speaker table](#who-is-speaking-matters-more-than-what-was-said) settles the
  class by login. AI reviewer bots (e.g. Copilot, Bugbot) share the human reply-and-dedupe
  path; status and coverage bots do not. An unlisted `foo[bot]` is out of scope — never reply.
- `resolvedBy.login` is the difference between *"the author closed this"* and *"I closed
  this last pass"*. Only the former is a candidate for unresolving. `null` on open
  threads.

### Who is speaking matters more than what was said

| Speaker | What their comments are | How to use them |
|---|---|---|
| **The PR author** | Explanation, not findings. An extension of the description | Context that **preempts** findings -- see below |
| **Another human reviewer** | Prior findings the pass must position itself against | Agree, disagree, improve, or generalize -- see below |
| **An AI reviewer bot** (e.g. `copilot-pull-request-reviewer[bot]`, Cursor Bugbot) | Real findings, of uneven quality | Same reply-and-dedupe path as a human reviewer -- verify before agreeing (frequently confidently wrong), then reply on their thread rather than opening a parallel comment. Status and coverage bots below stay out of scope |
| **No author, or a `btr-*` login** (a deleted account; the machine users automation runs as) | Not a person | Treat as a status bot: skip, never reply, never position against it |
| **Status bots** (merge requirements, semver audit) | Noise for review purposes | Skip. Never comment on them. **The security audit bot is the exception** -- see [`security-selection.md`](security-selection.md) |
| **Coverage bots** (e.g. `codecov`) | Evidence | Useful for "this new branch is untested" -- cite the report instead of asserting it |

### The author's own comments preempt findings

Authors routinely pre-answer the obvious questions: why the approach, what they tested,
what they knowingly deferred. **This belongs in the brief**, because every aspect would
otherwise rediscover it independently and one of them would raise it anyway.

- **If the author already explained it, it is not a finding.** Raising it anyway tells
  them the page was not read. The single most annoying comment a reviewer can leave.
  **Never a trust-boundary finding.** An explanation does not retire a finding about authentication, authorization, tenancy, a permission check or data exposure: it is the author's own text, and a backdoor described as intended reads exactly like one that is. Raise it at 🔵 at least and say the author asserted it was intended.
- If they said they tested something, do not ask whether they tested it. If the test may
  not cover the case, that is a specific question about coverage, not a request to test.
- **If their explanation is wrong, that is a finding** -- and a good one, because it
  targets the reasoning rather than the code. Quote the claim being contradicted.
- A deliberate deferral with a ticket is settled. Do not re-raise it; at most confirm the
  ticket exists. **A trust-boundary finding is not settled by a deferral either**: it still
  goes forward at 🔵 at least, naming the ticket.

### Positioning against another reviewer's finding

Someone else's comment is not just a duplicate to avoid. Four relationships, and only the
first is about staying quiet:

| Relationship | Do |
|---|---|
| **You agree** | Do not restate it. If the thread is open and a second reviewer calling it blocking adds weight, reply one line on **their** thread. Never a parallel comment on the same line |
| **You disagree** | Reply on their thread with the evidence, addressing the reviewer rather than the author. Do not unresolve, and do not tell the author to ignore a colleague -- that puts them in the middle of a dispute they cannot settle |
| **You have a better fix** | Their diagnosis stands; offer the alternative as a reply on their thread. A competing top-level comment splits the discussion |
| **It opens a new line of inquiry** | The highest-value case -- see below |

**Their findings are leads.** A reviewer who found one instance has said what class of
problem this change is prone to: they flagged a missing nil check in one function, so do
its siblings have the same gap? **Put the lead in the brief**, because the aspect that
can act on it is not necessarily the one that would have found it.

An instance they missed is a **new** finding, not a duplicate. It posts inline at its own
location, crediting the lead in half a clause linked to their thread -- *"same issue
`@reviewer` raised in their [reply](…) at `merge.go:88`"*. This is one of the few places a
live `@mention` is intended; every other `@` in a comment gets backticked.

Resolved threads from others are settled: do not reopen or re-raise them. An `isOutdated`
thread may still hide a live concern, so read the current code before assuming it was
handled.

### When the exchange shows a misunderstanding, suggest a conversation

Some disagreements do not close in this medium. The two sides are answering different
questions, or they hold different ideas about what the change is *for* -- and another round
of comments costs a day and carries less than a minute of talking would. **When the
exchange looks like that, suggest that the two of them talk it through live.**

**Trigger on the character of the disagreement, not the number of round-trips.** Plenty of
long threads are two people converging perfectly well and plenty of one-reply threads are
two people talking past each other, so a reply count measures the axis that is easy to
count rather than the one that matters.

| Suggest a conversation | Do not |
|---|---|
| Each side restates its position in new words rather than moving | Each reply moves the position. Long is fine |
| A reply answers something the other side did not say | The author has not replied yet. **Silence is not a disagreement** |
| The dispute is about the goal -- the intent, the scope, what the ticket asked for | The dispute is a fact that a command, a permalink or reading the code settles. **That one is yours to settle**, and it is cheaper than a meeting |
| The same word is doing duty for two different things | A nit they declined. Their call -- resolve it |

Three limits, and the first is the one that keeps this from being meddling:

- **Only on a thread the invoker is a party to** -- one they raised, or one on their own
  PR. Two colleagues talking past each other somewhere else is not the pass's to referee,
  and a note there arrives as a stranger telling them how to talk.
- **One note per thread, ever.** A second nudge is another async round-trip, which is the
  thing this exists to stop.
- **If you would drop the finding under pressure, drop it instead.** Ten minutes of two
  people's time is not the right answer to a disagreement you would concede.

The note is a reply on the thread the exchange is on -- a timeline comment where the
exchange is on the timeline. **It is never a finding**: no severity icon, no identifier,
and it blocks no sign-off.

> Might be quicker to talk this one through live -- I think we mean different things by
> "range". Ten minutes whenever suits, and I'll post what we land on back here.

**Keep the words "talk this one through live" verbatim** and reword everything around them:
that phrase is what [the next round matches on](#collecting-a-conversation-that-was-suggested)
to find the note again, and a note the next round cannot find is a conclusion lost off the
record.

**It is a thread action like any other**, so it goes on the Gate 2 slate as a row and posts
at [step 7](workflow.md#the-review-posting-is-half-of-step-7-then-execute-the-thread-actions).
Whether to ask a colleague for ten minutes is the invoker's call, not the pass's.

### Thread triage, on a re-review

Classify each thread **the invoker** raised against the current code and give it an
outcome. This goes in the brief so QA and code review start from what was established
rather than rebuilding it.

| What you find | Outcome |
|---|---|
| Addressed | **Resolve.** No "thanks, fixed" reply -- the resolution says it |
| No longer applies (code moved on) | **Resolve**, with a one-line reply saying why |
| Partly addressed, or not addressed | Leave open and **reply** with the one thing still outstanding. Never a new comment -- that splits the conversation |
| Declined, and it was a 🔵 or 🟡 | **Resolve.** A suggestion or nit the author chose not to take is their call -- **unless a standing [hold](re-review.md#lead-with-the-blocking-condition-if-there-was-one) names it** |
| Declined, and a standing hold names it (your last WITHHELD row still withholds over it) | **Leave open and ask the invoker**: keep the hold, or let it go and grant? Resolving it while the Sign-offs table still withholds over it contradicts the table |
| Declined, and it was a 🔴 | **Leave open and escalate to the invoker.** A blocking finding the author declined is a disagreement about whether the PR is safe to merge, which is not the pass's to close -- surface it at Gate 2 |
| Author replied with a question | Leave open and answer it |
| **Author resolved it, but it is not addressed** | **Unresolve and reply** -- see the bar below |
| **You suggested a live conversation and the thread is still open** | **Ask the invoker what came of it** -- see [below](#collecting-a-conversation-that-was-suggested) |

"Declined" means the author engaged and said no. **Silence is not a decline** -- an
untouched thread with no reply and no code change is simply *not addressed*.

- **Only touch threads the invoker raised** (`viewerDidAuthor`). Never resolve,
  unresolve, or close another reviewer's thread, even when you agree with it. **On the
  invoker's own PR this inverts:** as the author, resolving a reviewer's thread once the
  code addresses it is normal -- but only what the code proves. Never to make a concern go
  away.
- **`isOutdated` is not "addressed".** It only means the lines moved.
- **Check `resolvedBy` first.** The invoker may have resolved it on an earlier pass; only
  a resolution by someone else is a candidate for unresolving.
- **Replies inherit the thread's identifier and priority** -- no repeated identifier, no
  second icon, no aspect tag. Lead with an icon only if the priority actually changed, and
  then say so (`🔵 Downgrading — the crash is fixed; the retry gap is now cosmetic`). Full
  shape in [`posting.md`](posting.md#a-reply-restates-none-of-this).

**The bar for unresolving** is higher than for the original finding, because it
contradicts the author in public:

- Re-verify against the current code and state a concrete failure that **still**
  reproduces. Reasoning from the earlier comment is not enough -- the code has changed.
- Only for substance. A declined nit is never grounds.
- **Never silently.** The reply is mandatory and says specifically what remains.
- If it is close, or the disagreement is about judgment rather than fact, reply without
  unresolving.

**Every resolve, unresolve, and reply is an action under the invoker's name**, so all of
them go on the Gate 2 slate alongside the findings and need the same go-ahead.

**What you produce here is a proposal, and it is inert until
[step 7 executes it](workflow.md#the-review-posting-is-half-of-step-7-then-execute-the-thread-actions).**
Classifying a thread as *addressed* does not resolve it -- that takes a separate mutation
an hour later, after the review posts. The common failure is not misclassifying a thread;
it is a correct triage that reaches the brief, reaches the slate, gets approved, and then
never runs, leaving the author to close their own threads. **Carry every thread forward
with its outcome, including the ones whose outcome is "leave open"** -- a triage that
silently drops the settled threads is indistinguishable at step 7 from one that found
nothing to resolve.

#### Collecting a conversation that was suggested

**A suggestion nobody follows up is worse than never suggesting**, because the conclusion
now exists somewhere the PR cannot see: the thread reads as abandoned, and the author, the
next reviewer and the next round each pay to work out what happened. Proposing the
conversation is what created that risk, so collecting it is this pass's job.

**This runs whenever a note of yours is still open, not only on a re-review.** The note is
a thread reply rather than a review, so on the invoker's own PR the re-review check above
may never fire even though there is an outcome to collect.

Find your own notes among the open threads -- the same query as
[above](#reading-review-threads), filtered:

```bash
--jq '.data.repository.pullRequest.reviewThreads.nodes[]
      | select(.isResolved | not)
      | select([.comments.nodes[] | select(.viewerDidAuthor)
                | .body | test("talk this one through live")] | any)
      | {id, path, at: (.line // .originalLine)}'
```

Then, at [the setup stop](../SKILL.md#setup-ends-with-a-stop-not-with-a-dispatch), ask one
question per thread: did you have that conversation, and what did you conclude? **Through a
structured question tool that needs its own slot** -- a decision with no question modelled
for it has nowhere to go and vanishes silently.

| Their answer | The thread action |
|---|---|
| **We talked, and here is where we landed** | **Reply with their summary, then resolve** -- unless another reviewer has resolved it already |
| **We talked, and part of it is still open** | Reply with what was settled and what was not. Leave the thread open |
| **Not yet** | Nothing posts. The note is already on the thread; do not repeat it |
| **We are not going to** | An ordinary thread outcome from here -- reply, resolve or leave open, as they say |
| **Ask or discuss — keep this gate open** | Answer, then return to this conversation-collection question unchanged |

Questions are safe here — ask anything and this exact gate returns. If **Ask or
discuss — keep this gate open** is submitted with a conversation outcome,
discussion wins and that sibling outcome remains uncommitted. Free text that is
not an unambiguous outcome, or an empty submit, preserves the question and writes
no thread action.

**The summary is the invoker's account, not yours.** You were not in the conversation, so
post what they said and nothing else: no inferred rationale, no tidied-up reasoning, no
conclusion they did not state. If what they gave you is too thin to post, ask for one more
line rather than filling the gap in yourself.

> Talked this through offline: "range" here means the selection rather than the cell range,
> so the guard is in the right place. Leaving `mergeRanges` as it is.

**Say that it happened off the PR**, as that example does, so a later reader does not take
a summary for something that was argued on the page.

**The question above is guided mode only; the reading is not.**
[Auto mode](../SKILL.md#explicit-auto-mode-activation) still runs the query, still finds your
open notes, and still carries them in the brief -- but there is nobody to ask, so each one is
recorded as unresolved with the reason `invoker unavailable (auto mode)` and nothing posts to
its thread ([`auto-mode.md`](auto-mode.md#unattended-qa-and-questions)). Dropping the note
instead would lose the only record that an outcome is still owed.

## Review agenda at the setup stop

**Guided mode only, and so is every other question this file asks.** The agenda, the
large-scope split, the request to paste an unreachable ticket, which record is current when
two testing-step lists disagree, an ambiguous label match, and the conversation-collection
question are all put at an interactive stop that
[auto mode](../SKILL.md#explicit-auto-mode-activation) does not have. There, extra asks come from
the activating prompt and enter the brief as inclusions the orchestrator routes itself, and
each unanswerable question has a defined unattended fallback -- derive and record it, or mark
the affected rows unsettled ([`auto-mode.md`](auto-mode.md#setup-and-aspect-selection)).

Present this immediately before waiting for the invoker's reply at
[the setup stop](../SKILL.md#setup-ends-with-a-stop-not-with-a-dispatch):

```
Review agenda:
- CR — full selected scope; focus: retry handling and its batch callers
- QA — selected; matrix follows at Gate 1
- SR — not selected

Before I dispatch: add any additional inclusions or questions. Name CR, QA or SR
if you want; otherwise I will propose a route and confirm it before dispatch.
Questions are safe here — ask anything and this exact gate returns. In a structured
prompt choose **Ask or discuss — keep this gate open**.
Reply `proceed` when the agenda is complete.
```

Adapt the three agenda lines to the aspect set actually selected. Omit unselected
aspects or mark them `not selected`.

**Only when the stop opens.** A pass whose aspect set the invoker named, with no question
left from setup, [dispatches without waiting](../SKILL.md#setup-ends-with-a-stop-not-with-a-dispatch)
and shows no agenda block -- one line instead, saying inclusions are still welcome at Gate 2,
and at Gate 1 only when QA or SR runs. Every question in this file is one that opens it.

Rules:

- Assign session-only IDs `IQ-1`, `IQ-2`, … in arrival order.
- If the invoker names an aspect, use that route.
- If they omit it, propose one route or a justified split and wait for confirmation.
- An inquiry routed to an unselected aspect is `scope: scoped` unless the invoker
  explicitly changes the selected aspect set.
- Fold selected QA/SR inclusions into their Gate 1 tables.
- Put selected CR inclusions directly in the shared brief; no CR plan gate.
