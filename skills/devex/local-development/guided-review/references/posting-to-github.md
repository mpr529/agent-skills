# Posting a review to GitHub

Mechanics for [step 7](workflow.md#7-post). What goes *in* the body is
[`posting.md`](posting.md); this is how it gets there. Everything here uses the `gh` CLI.

**Read this at step 7, after Gate 2.** The one exception is
[anchoring](#anchoring-comments-to-lines), which [step 5](workflow.md#verify-every-inline-anchor-before-the-walk)
needs *before* the walk -- a bad anchor fails the whole submit, so it has to be caught
while the comment can still be changed.

## The payload tool

Anchor checking, assembly, verification and identifier linking run through the committed
[`scripts/review_payload.py`](../scripts/review_payload.py) -- covered by its own
unittest suite (`tests/guided-review/test_review_payload.py`) -- rather than a script
hand-written fresh on every pass. Set `GUIDED_REVIEW_DIR` to the skill root of *this exact
loaded copy* -- the directory that holds `SKILL.md` and `scripts/`, one level above this
file's `references/` -- wherever the skill was loaded from on this
machine or in this session, not a path inside the repository under review, which has no
relationship to where the skill lives. Name it once, directly, and reuse the one path for
every subcommand below; there is no portable shell trick for a running instruction file
to report its own location, so this is a value you supply, not one you derive:

```bash
GUIDED_REVIEW_DIR=/absolute/path/to/the/loaded/guided-review   # holds SKILL.md and scripts/
PAYLOAD_TOOL="$GUIDED_REVIEW_DIR/scripts/review_payload.py"
```

### Watermark identity

Captured once at [setup](setup.md#watermark-identity) and carried in the brief — never
re-derived here. Cursor with selection Auto is already model `Cursor (Auto)` from setup.
**Harness, model, and skill are always named**, on the review
summary and on every inline comment alike; `watermark` and `assemble` refuse to stamp
without them:

```bash
WATERMARK_ARGS=(--github-user "$ME" --skill guided-review \
  --tool "<harness>" --model "<model>")
# --model-selection "<Auto|...>" only when the harness picks the model.
# Cursor with selection Auto is already settled at setup:
#   --tool Cursor --model-selection Auto --model "Cursor (Auto)"
```

### Standalone stamping

For every issue-comment body and thread reply — the in-progress claim, each edit of
`$CLAIM_ID`, and REST replies — write the plain text to a UTF-8 file, stamp it, then pass
the result to `gh`:

```bash
. "$REVIEW_DIR/state.env"   # first: shell state does not survive between commands
: "${REVIEWED:?not set -- source $REVIEW_DIR/state.env}"
printf 'Reviewing now at %s — code review and QA. Will follow up with both.' "${REVIEWED:0:7}" > $REVIEW_DIR/post-body.md
python3 "$PAYLOAD_TOOL" watermark \
  --body $REVIEW_DIR/post-body.md \
  --output $REVIEW_DIR/post-body.watermarked.md \
  "${WATERMARK_ARGS[@]}"
gh pr comment <n> --body-file $REVIEW_DIR/post-body.watermarked.md
```

`assemble` stamps the review summary and every inline comment; `verify` rejects any missing,
duplicated, malformed, or mismatched watermark in the assembled payload. Stamping is payload
shape, not a substantive edit — every replacement body gets stamped, including edits to text
the invoker already approved.

A **`DELETE` on `$CLAIM_ID` has no body and no watermark.** The identifier-link **`PUT`
operates on the review body `assemble` already stamped** — do not run `watermark` again on
the linked copy.

**The utility never grants publication consent and never calls `gh`, a shell, or any other
external executable.** It only reads and writes the files you name it and reports
diagnostics on stderr with a `STOP:` prefix on failure. Every GitHub write in this file is
still an explicit `gh api` call you run yourself, and in guided mode every one of the writes
below still lands only after the human's posting choice at Gate 2 (**Post or continue** with every
sign-off ticked, or 6f's **Post the review**) -- the tool prepares and
checks the payload; it does not decide whether, or when, to post it.

### In auto mode

[Explicit auto-mode activation](../SKILL.md#explicit-auto-mode-activation) is what stands in for
that publication yes, and it covers the informational review, its identifier edit, and replies
on matching existing review threads (human or AI reviewer): `event: COMMENT`, every consent flag `no`, then the
`PUT` on that same review, then the REST replies. Pass `--mode auto` to both
subcommands so the boundary is enforced by the tool rather than by the body being written
correctly:

```bash
python3 "$PAYLOAD_TOOL" assemble --mode auto \
  --body $REVIEW_DIR/review-body.md --comments $REVIEW_DIR/review-comments.json \
  --event COMMENT --commit-id "$POST_COMMIT" --output $REVIEW_DIR/review.json \
  "${WATERMARK_ARGS[@]}"

python3 "$PAYLOAD_TOOL" verify --mode auto --payload $REVIEW_DIR/review.json \
  --code-consent no --qa-consent no --security-consent no \
  --post-code yes --post-qa yes --post-security no
```

`--mode auto` fails the assemble on any event other than `COMMENT`, and fails the verify on
any consent `yes` and on any `QA +1` or `security +1` string in the body -- including one
inside a withheld explanation. `$POST_COMMIT` is
[the pinned sha](auto-mode.md#moving-head), which is `$REVIEWED` unless the head moved once.

**The flag is a caller-supplied assertion, not mode detection.** The tool has no way to know
which mode the pass is in; it defaults to `guided` and checks what you tell it. Omitting
`--mode auto` on an auto pass is therefore silent -- the payload verifies against the guided
rules and the auto boundary is never applied to the one review that has no human behind it.
Pass it on both subcommands, every time.

**The rest of this file's writes stay off in that branch**, except the reply recipe below.
No in-progress comment to post or edit, no resolve or unresolve, no
label, no re-run. Guided mode's rules are otherwise untouched.

## One review, not N comments

Post the whole review in a single API call. Creating comments one at a time
(`gh pr comment`, or repeated `POST .../comments`) sends the author one notification per
comment and scatters the findings across the timeline. **A combined pass makes this worse
in proportion to the aspect count** -- three aspects' findings arriving as eleven
notifications is the failure this skill exists to prevent.

Write the body and the inline comments to their own UTF-8 files -- review bodies contain
backticks, quotes, em-dashes and newlines that shell escaping mangles, and the sign-off
markers are literal strings that must survive intact.

**Revalidate the final post-audit inline array against the commit id you will pass to
`assemble` immediately before calling it.** After audit (and, in auto mode, [moving-head](auto-mode.md#moving-head)
reconciliation), the array is fixed. For each entry, confirm path/side/line occurs in that
pinned diff; if not, re-anchor to a relevant changed line -- **re-quoting `anchor_line` to
that line's content**, or the quote check fails at the new line -- or move the finding to the
non-inline fold. Step 5's walk-time check is not enough — audit survivors and moving-head
copies can shift anchors after it.

Then hand the files to `assemble`, which writes one deterministic payload:

```bash
python3 "$PAYLOAD_TOOL" assemble \
  --body $REVIEW_DIR/review-body.md \
  --comments $REVIEW_DIR/review-comments.json \
  --event COMMENT \
  --commit-id "$REVIEWED" \
  --output $REVIEW_DIR/review.json \
  "${WATERMARK_ARGS[@]}"

gh api repos/{owner}/{repo}/pulls/<n>/reviews -X POST --input $REVIEW_DIR/review.json
```

`--comments` takes the inline-comment array on its own -- `[{"path", "line", "side", "body",
...}, ...]` -- and `assemble` wraps it with `event`, `commit_id` and `body` into the payload
GitHub expects. `{owner}/{repo}` is filled in automatically by `gh` when run inside the
repo. Get `<n>` from `gh pr view --json number` if you were given a branch instead of a
number. `$REVIEWED` is [the commit setup captured](setup.md#1a-what-is-under-review) --
[pinning](#pin-the-review-to-the-commit-you-read) below says why it belongs at assembly
time rather than patched in afterward. `--output` and every other path here are yours to
choose; the tool writes exactly what you name.

> [!WARNING]
> **`event` comes from the consent ledger.** `APPROVE` when it has `code: yes`, `COMMENT`
> otherwise -- `COMMENT` is also the only value GitHub accepts on the invoker's own PR.
> `verify` fails the payload if the two disagree. `assemble --event` also
> accepts `REQUEST_CHANGES` when the invoker asked for that verdict specifically -- `verify`
> treats it exactly like `COMMENT` for the code-consent rule (it never satisfies `code:
> yes`, which requires `APPROVE`). `REQUEST_CHANGES` bodies are **never read by Raven**, so
> a `QA +1` or `security +1` inside one grants nothing on GitHub -- `verify` fails closed on
> `qa-consent yes` or `security-consent yes` under this event for the same reason, rather
> than reporting a payload verified that Raven would silently ignore. See
> [`posting.md`](posting.md#security-1-is-read-by-a-tool-so-its-rules-are-exact).

### The uncurated disclosure suffix

**This is guided mode's mechanism.** [Auto mode has no walk and no Gate 2 to waive
one at](auto-mode.md#informational-body-and-locked-consent) -- it carries no disclosure
suffix and no footer line defining one, because a human waiver is exactly what neither
exists there. The rest of this section describes the guided branch.

**One thing licenses this suffix, and it is not a property of the finding: the invoker
waived the walk over it.** An explicit *"post them"*
([the fast path](gates.md#6c-the-fast-path-is-the-invokers-to-invoke)), given before these
comments post. The suffix *records* that decision; it does not stand in for one. **A finding
the walk simply did not reach does not get marked up and posted** -- its aspect is
[held entirely](posting.md#posting-only-part-of-the-pass) and nothing from it goes out. **In
auto mode this "unwalked" concept does not exist**: audit is the curation substitute for the
whole post-prune slate, and every survivor posts -- no aspect is held for lack of a human walk
that pass was never going to have.

**Disclosure is not consent, and this is the failure the marker makes easy.** *"(not reviewed
by me)"* on a comment the invoker never saw is honest about the wrong thing: it publishes an
ask under their name that they never agreed to make, and it reads as compliant *because* it is
labelled. **If you are reaching for this suffix and cannot name the moment they said "post
them", the answer is the hold, not the marker.**

The suffix goes at the end of that comment's `body`, separated by a blank line so it renders
on its own line:

```json
{ "path": "sync.go", "line": 62, "side": "RIGHT",
  "body": "🟡 **TD-004 · Finding(CR):** Retries skip 429 under load.\n\n**Suggestion:** Retry on 429 here too.\n\n**Impact:** Bursty callers see failures a retry would absorb.\n\n_(not reviewed by me)_" }
```

Any review carrying that suffix also needs the `**Unreviewed:**` footer line in the summary
`body`, which is what defines the marker. **Post both or neither.**

### Collapsed blocks, and nesting them

A collapsed block is raw HTML plus a fenced block inside it. The blank lines after
`</summary>` and before `</details>` are load-bearing -- without them GitHub renders the
fence as literal text:

```json
{ "path": "connections/merge.go", "line": 88, "side": "RIGHT",
  "body": "🔴 **TD-001 · Finding(CR):** Return early when `in` is empty.\n\n**Suggestion:** Empty check at top of `mergeRanges`.\n\n**Impact:** `mergeRanges(nil)` panics.\n\n<details><summary>Repro — panics on nil input</summary>\n\n```go\nmergeRanges(nil) // panic: index out of range [0] with length 0\n```\n\n</details>" }
```

Nesting works, and **the blank lines are load-bearing at every level** -- an inner
`<details>` that opens immediately after the outer `<summary>` line, with no blank line
between them, is the common way to get one rendered as literal text:

```json
{ "body": "<details><summary>1 finding with no code location: 1 🟡</summary>\n\n🟡 **TD-005 · Finding(QA):** The doc_plat_client job bisects into this PR.\n\n**Suggestion:** Treat as related until bisect proves otherwise.\n\n**Impact:** May share a root cause with the acceptance failure.\n\n<details><summary>Bisect — red from `a424b84f` on</summary>\n\nGreen once in that range, on `9f61a5c4`.\n\n</details>\n\n</details>" }
```

Both `</details>` tags are required and neither is optional-by-convention. **Open the
posted review and expand both levels once** -- a mis-nested fold renders as visible HTML,
which is worse than not folding at all.

Two places in this skill nest by construction: the non-inline findings fold holding a
finding with its own evidence fold, and
[the evidence table's settled-rows fold](posting.md#past-eight-rows-fold-the-settled-ones)
inside an outer table fold.

## Pin the review to the commit you read

GitHub's `commit_id` **defaults to the most recent commit in the PR at submit time**, which
is not necessarily the commit the aspects read -- so `assemble` requires `--commit-id`
outright rather than leaving it optional. Capture the full sha
[at setup](setup.md#1a-what-is-under-review), before anything was read, and carry the one
value through to assembly:

```bash
REVIEWED=$(jq -r .headRefOid $REVIEW_DIR/pr.json)   # at setup, from its single fetch
# ... dispatch, execute, reconcile, curate ...
python3 "$PAYLOAD_TOOL" assemble --body ... --comments ... --event COMMENT \
  --commit-id "$REVIEWED" --output $REVIEW_DIR/review.json \
  "${WATERMARK_ARGS[@]}"
gh api repos/{owner}/{repo}/pulls/<n>/reviews -X POST --input $REVIEW_DIR/review.json
```

Then the sha GitHub records is the sha the review covers, the footer's `**Commit:**` line
reports one sha instead of explaining a discrepancy, and **the next round's `range-diff`
has an exact starting point** ([`re-review.md`](re-review.md)).

Three things to know before relying on it:

- **The record is immutable.** `PUT .../reviews/<id>` takes only `body`, so a review posted
  against the wrong commit cannot be re-pointed afterward. Get it right at POST time.
- **Inline anchors are validated against the pinned commit**, not the head. That is usually
  what you want -- the lines the aspects read are the lines that exist there -- but a
  `line` that only exists in a *later* commit will 422.
- **Pinning to a non-head commit can render comments outdated.** GitHub's wording: "Not
  using the latest commit SHA may render your review comment outdated if a subsequent
  commit modifies the line you specify as the position." An outdated comment still shows,
  collapsed, with its original diff hunk -- acceptable, and more honest than attributing
  the review to code nobody read.

> [!IMPORTANT]
> **A multi-aspect pass runs long enough for the head to move**, which is why
> [the pre-post re-read](workflow.md#re-read-the-pr-immediately-before-posting) checks it. If
> it moved, prefer reading the small delta and pinning to the new head over posting against
> a stale sha -- but re-verify every anchor first, because they were all computed against
> the old one.
>
> **Auto mode bounds that judgement instead of leaving it open:** `POST_COMMIT` **moves off `$REVIEWED` at most once** — resetting to the safe original pin is not a second retarget. It re-pins once, and on a second move sets `POST_COMMIT = REVIEWED` and posts `ORIGINAL` at that pin. **The footer reports both shas -- `reviewed` and `head at post` -- on either move, not only the second**, so the first re-pin is never misread as the aspects having re-read the newer delta. See [`auto-mode.md`](auto-mode.md#moving-head).

## Anchoring comments to lines

- `line` is the line number in the **final** state of the file. `side` is `RIGHT` for
  added or unchanged lines, `LEFT` for deleted lines.
- **The line must appear in the PR diff**, or the whole call fails with
  `422 Unprocessable Entity` and **no comments are posted at all**. One bad anchor out of
  nine takes the other eight down with it. `check-anchors` is what verifies this -- run it
  before the walk, per [step 5](workflow.md#verify-every-inline-anchor-before-the-walk), and
  again on the final array immediately before `assemble`. Do not read the diff and compare
  lines by hand; both checks are string comparisons and the utility reports only the
  failures.
- To span a range, add `start_line` (and `start_side`) alongside `line`:

  ```json
  { "path": "a.go", "start_line": 40, "line": 47, "side": "RIGHT", "body": "..." }
  ```

- For a finding whose real location is outside the diff, anchor to the nearest in-diff line
  and name the true location in the comment text (`the caller at util.go:210`), or set the
  location to none and let it go in the body's non-inline fold.

## Check the payload before submitting

`verify` runs every check below against the assembled file and fails closed with one
`STOP:` line per problem. Run it every time, after assembling and before the POST -- neither
half of the payload is recoverable afterward: a cross-reference cannot be reliably deleted,
and `commit_id` cannot be changed.

```bash
python3 "$PAYLOAD_TOOL" verify \
  --payload $REVIEW_DIR/review.json \
  --code-consent no --qa-consent yes --security-consent no \
  --post-code yes --post-qa yes --post-security no
```

The six flags are the [Gate 2 consent ledger](gates.md#6e-the-closing-gate-approvals-and-post-or-inquire) --
`--*-consent` is what was granted, `--post-*` is which aspects are in this posting moment --
transcribed by hand from that immutable record; `verify` does not read the ledger for you,
it checks the payload against what you tell it the ledger says.

**Any mismatch stops the post.** Fix the payload or return to the invoker; do not submit
and correct afterward. The posting choice (**Post or continue**, or 6f's **Post the review**) authorizes
only the payload its own selections produce; it cannot fill in a missing sign-off answer.

**A hold may name a finding this review does not carry** only when it is still open on an earlier
round's thread. Pass each such identifier as `--on-page-id TD-004`, repeated per identifier, from
the identifiers `scan-pr` reported at setup.

### What it checks

- **Watermark on the summary body and on every inline comment.** Each must end with exactly
  one valid `ai-review-watermark` suffix naming harness, model, and skill — missing,
  duplicated, malformed, mismatched, or incomplete stamps fail closed before accidental-reference and consent checks run.
- **Accidental references, in the summary body and in every inline comment.** A bare
  `#123` posts a cross-reference on that issue or PR, and a bare `@name` notifies that
  user -- both irreversible in practice, and both easy to produce from ordinary prose
  ("collides share #2 with #1") or from unbackticked annotations (`@Column`). `verify`
  scans the summary body and every entry in `comments`, prefixing a diagnostic from an
  inline comment with `comments[i]` so you know which one to fix. **The one intended
  `@mention`** is crediting another reviewer whose finding generalized
  ([`setup.md`](setup.md#positioning-against-another-reviewers-finding)); license it (and
  only it) with `--allow-reference '@reviewer-a'` rather than backticking it -- backticking
  changes how the credit reads. Repeat the flag for each licensed reference:

  ```bash
  python3 "$PAYLOAD_TOOL" verify --payload $REVIEW_DIR/review.json \
    --allow-reference '@reviewer-a' \
    --code-consent no --qa-consent yes --security-consent no \
    --post-code yes --post-qa yes --post-security no
  ```

  Every other `@` and every stray `#` still needs backticking or rephrasing before
  `verify` will pass -- `--allow-reference` licenses only the exact tokens named, never a
  whole comment or the review generally. **A licensed token that never actually appears
  fails too**, with `STOP: unused --allow-reference: '@reviewer-a' ...` -- a stale licence
  left in the command line would otherwise silently pre-authorize some unrelated future
  reference that happens to reuse the same token, with nobody having reviewed that.
- **Marker counts and tokenization.** Rosie splits the body on whitespace and requires a
  token that is *exactly* an approval word before it runs either sign-off pattern, so a
  marker wrapped in backticks or closed by `**` counts toward the occurrence total but is
  read by nothing -- the same failure mode as
  F12 (`tests/guided-review/invariants.md`). `verify` checks both: exactly
  one occurrence of `QA +1` and one of `security +1` when the matching consent is yes, zero
  of each when it is not, zero occurrences of the legacy `+10` combined-grant form
  regardless, and a `STOP:` when a marker that is expected is not a bare
  whitespace-delimited token. See
  [`posting.md`](posting.md#security-1-is-read-by-a-tool-so-its-rules-are-exact).
- **The consent ledger, against the payload's actual content** -- fail-closed even when a
  `--post-*` flag itself is wrong:

  | Ledger answer | Requires |
  |---|---|
  | `code: yes` | `"event": "APPROVE"` |
  | `code: no` (or any non-yes) | `event` is not `APPROVE` — usually `COMMENT` |
  | `qa: yes` | exactly one `QA +1`, in a **GRANTED** table row |
  | `qa: no` | zero `QA +1` strings anywhere in the body |
  | `security: yes` | exactly one `security +1`, in a **GRANTED** table row |
  | `security: no` | zero `security +1` strings anywhere in the body |

  **`qa: yes` and `security: yes` are additionally rejected outright when `event` is
  `REQUEST_CHANGES`** -- Raven never reads a `REQUEST_CHANGES` body at all, so a granted
  marker inside one would report as verified while granting nothing on GitHub.

  The visible Sign-offs table lists only aspects in this posting moment — one **GRANTED**
  or **WITHHELD** row each, markers only where the ledger says yes. Aspects not in this post
  have no row ([`posting.md`](posting.md#sign-offs-come-first)).

  **Every WITHHELD row gives a reason the author can act on.** A bare **WITHHELD**, or a reason
  that only says a box went unticked (*not selected at Gate 2*, *not selected*, *unticked*),
  stops the post. Every identifier in a row's findings sentence must appear elsewhere in the
  body or in an inline comment, or be passed with `--on-page-id`. The *Reviewer's note* after
  it is free text and is not checked.
- **Payload shape.** `event` is `COMMENT`, `APPROVE`, or `REQUEST_CHANGES`, `commit_id` is
  a 40-character sha, `body` is non-empty, and every inline comment has `path`, `line`,
  `side`, `body`, and a matched `start_line`/`start_side` pair when either is present.

## Linking the identifiers after posting

The summary body references findings by identifier, and
[every one of those references is a link](posting.md#every-reference-to-a-finding-is-a-link-and-backticks-are-not-one)
-- but the ones this review is posting cannot be links in the first call, because a review
posts as one request and the body cannot link to comments that do not exist yet.

**References to findings that already exist -- an earlier round of yours, another
reviewer's -- are links in the first call.** Their URLs are in the brief or one `gh api`
call away, and leaving them for the `PUT` puts them behind the one step here that is
allowed to fail.

```bash
# 1. post, capturing the review id
REVIEW_ID=$(gh api repos/{owner}/{repo}/pulls/<n>/reviews -X POST \
  --input $REVIEW_DIR/review.json --jq .id)

# 2. save the comment listing -- every posted comment leads with its own
# identifier, so `link` derives the map rather than you matching excerpts up.
# Fetch it again: the pre-post copy of this file lacks the comments just posted
gh api repos/{owner}/{repo}/pulls/<n>/comments --paginate > $REVIEW_DIR/pr-comments.json

# 3. link the identifiers in a copy of the posted body
jq -j -r '.body' $REVIEW_DIR/review.json > $REVIEW_DIR/review-body.posted.md
python3 "$PAYLOAD_TOOL" link \
  --body $REVIEW_DIR/review-body.posted.md \
  --from-comments $REVIEW_DIR/pr-comments.json \
  --review-id "$REVIEW_ID" \
  --allow-unlinked TD-004 \
  --allow-unlinked KC-002 \
  --identifier TD-001 \
  --identifier TD-002 \
  --identifier TD-003 \
  --output $REVIEW_DIR/review-body.linked.md

# 4. read the counts back and inspect the diff before PUT -- see below
diff $REVIEW_DIR/review-body.posted.md $REVIEW_DIR/review-body.linked.md

gh api repos/{owner}/{repo}/pulls/<n>/reviews/$REVIEW_ID -X PUT \
  -f body="$(cat $REVIEW_DIR/review-body.linked.md)"
```

The linked body keeps the watermark `assemble` already applied — `link` does not re-stamp,
and **this identifier-link `PUT`** must not run `watermark` again. An
[old-review supersession PUT](re-review.md#if-your-last-review-signed-off-and-should-not-have)
is a different write: it uses `watermark --append` so the pointer lands before one fresh
trailing watermark.

**`--review-id` is required with `--from-comments`, and the CLI enforces it.** The listing
is every inline comment on the PR, including your own earlier rounds', and a re-review
reuses identifiers across rounds -- so without the filter an earlier comment can capture
`TD-001` and the body links at the wrong thread. The duplicate-identifier guard is not a
substitute: a stale listing carrying *only* last round's comment is not a duplicate and
would link silently. Derived from one review, a repeated identifier is a real ambiguity and
fails closed rather than picking one.

**A hand-built `--links` map still works**, and the two can be combined -- for a reference
to another reviewer's existing comment, say, which is not in this review's listing. Where
both name the same identifier and disagree, that fails closed too.

**Deriving nothing is not an error.** A summary-only review has no inline comment to derive
from, and `--links` may carry the whole map on its own -- so an empty derived map is an
empty contribution, and `link` prints `derived no links: N comment(s) matched review …`
rather than stopping. Read that line: it is also what a wrong `$REVIEW_ID` looks like, and
the count tells the two apart. Any identifier the body cites with no URL still fails closed.
Derived entries the summary body never mentions are dropped rather than demanded: an inline
finding the body does not cite is ordinary, and `--identifier` remains how you declare the
ones it does.

`link` only touches identifiers you *declare* -- a key in `--links`, a value in
`--allow-unlinked`, or a value in `--identifier`. Everything else that happens to share an
identifier's shape (a Jira ticket key like `LK-15361`, a technical token like `UTF-8`) is
left exactly as found, bare or backticked, because nothing declared it a finding reference
-- **but it is not left silent.** `link` prints one `skipped-undeclared <token>: <count>`
line per distinct undeclared token to stdout, alongside the `linked` lines, so a forgotten
`--identifier` for a real finding is visible at the read-back below rather than
indistinguishable from a harmless ticket key that was correctly left alone.
**Pass every finding identifier this pass assigned via `--identifier`** -- the same list
[printed once before posting](posting.md#assign-them-at-posting-not-on-the-slate), `row 1 →
TD-001 · row 4 → TD-002 · row 7 → TD-003` -- even the ones already covered by `--links`, so
a link forgotten from the map is still caught rather than silently skipped:

- Fails closed with `STOP: unlinked bare identifier: TD-002` when a declared identifier has
  no entry in `--links` and no `--allow-unlinked` licence, and with `STOP: mapped identifier
  has no bare occurrence: TD-002` when a mapped identifier never appears at all -- so a
  missed link is caught before the `PUT`, not after it, where catching it costs a second
  `PUT` on a body the author may already have read and replied to.
- **Never rewrites an identifier inside an existing Markdown link, including its
  destination.** An identifier-shaped substring embedded in a URL -- part of a permalink,
  say -- is left untouched; only a genuinely bare occurrence, or the declared identifier's
  own label, is in scope.
- **`--allow-unlinked` is for exactly one licensed exception: this review's own
  dismissed-block entries**, backticked and with no comment behind them. A *declared*
  identifier that is backticked anywhere else, or bare anywhere, is a reference that lost
  its link -- give it a mapping instead of allow-listing it. **Repeat each flag for each
  identifier** -- `--allow-unlinked TD-004 --allow-unlinked KC-002`,
  `--identifier TD-001 --identifier TD-002`, not a comma- or space-joined list -- as shown
  above.

### Read the counts back before PUT

`link` prints one `linked <id>: <count>` line per identifier it actually substituted --
i.e. one with a URL in `--links` -- to stdout, never into the linked body itself.
`--allow-unlinked` identifiers (`KC-002`, `TD-004` above) have no URL and are never
substituted, so they never print a `linked` line; do not expect one for them:

```
linked TD-001: 2
linked TD-002: 1
linked TD-003: 1
```

**Read this back against the identifier list before running the `PUT`.** A count of `1`
for an identifier referenced twice in the summary body is the same class of gap `verify`
exists to catch one step earlier -- the walk this restores is short: does every identifier
you expected to link appear here, and does its count match how many times you referenced
it? `diff` the posted and linked bodies too; a linked body that differs anywhere outside
the identifiers you expected is worth reading before it goes out. Only then run the `PUT`.

If a finding identifier was left off every one of `--links`, `--allow-unlinked`, and
`--identifier` -- a forgotten `--identifier TD-002`, say -- it prints instead as a
`skipped-undeclared` line, indistinguishable in format from a token that was correctly
left alone (a Jira ticket key, `UTF-8`) except by the identifier itself:

```
skipped-undeclared TD-002: 1
```

**Every `skipped-undeclared` line is worth reading by name.** One naming an identifier
from this pass's own list is the missed `--identifier` the read-back exists to catch; one
naming a ticket key or technical token is the expected, harmless case.

- **`PUT` takes only `body`.** That is the whole reason this works and also its limit: the
  event, the commit, and the inline comments are fixed at POST time.
- **Editing a review body does not destroy a marker inside it.** Raven's unedited-only
  filter applies to *issue comments*, not review bodies -- so this PUT is safe on a body
  carrying `security +1`. It would **not** be safe on the in-progress comment, which is why
  that comment must never carry a marker.
- **If the `PUT` fails, stop and say so; do not retry blindly.** The body is already
  posted with bare identifiers, which is legible -- greppable and speakable, just not
  clickable. That is a degraded success, not a failure to repair under pressure.

## Permalinks for comments and threads

The APIs hand you `html_url` directly -- build a URL by hand only when you have nothing but
an id.

```bash
# inline review comments — #discussion_r<id>
gh api repos/{owner}/{repo}/pulls/<n>/comments --paginate \
  --jq '.[] | {url: .html_url, path, line, user: .user.login, first: .body[0:60]}'

# timeline comments — #issuecomment-<id>
gh api repos/{owner}/{repo}/issues/<n>/comments --paginate \
  --jq '.[] | {url: .html_url, user: .user.login, first: .body[0:60]}'

# review summaries — #pullrequestreview-<id>
gh api repos/{owner}/{repo}/pulls/<n>/reviews --paginate \
  --jq '.[] | {url: .html_url, user: .user.login, state, commit: .commit_id[0:8]}'
```

| Fragment | Points at |
|---|---|
| `#discussion_r<id>` | An inline comment, in its file/diff context. What you want for a thread -- it lands on the thread, not just the comment |
| `#issuecomment-<id>` | A timeline comment |
| `#pullrequestreview-<id>` | A review's summary body plus its comment set |

- **The GraphQL thread query returns thread node IDs, not URLs.** `PRRT_kwDO…` is not
  linkable -- use the `html_url` of a comment in the thread from the REST call above,
  matching on `path` and `line`. Any comment in a thread opens the thread.
- **Cross-PR links are cross-references.** A permalink to a comment on a *different* PR
  posts a reference there. Within the PR under review -- the normal case -- nothing is
  notified.

## If the call fails

- **A 422 is almost always a bad anchor.** Bisect: resubmit with the comment array halved
  until you find the offender, then re-anchor it. **Do not fall back to posting comments
  individually** -- that produces exactly the notification storm this file opens by
  forbidding.
- **A 403** usually means the PR is on a fork with restricted permissions, or the token
  lacks `repo` scope. Report it rather than retrying.
- **A denial from the permission classifier is a configuration gap**, not something to work
  around. `gh api repos/<org>/*` needs an explicit allow rule when the CLI permission
  classifier is in `auto` mode (the CLI's approval mode — not
  [guided-review auto mode](../SKILL.md#explicit-auto-mode-activation)). Say which rule is
  missing and let the human add it.

## The in-progress comment

**Auto mode posts none of this.** There is no claim at dispatch, so there is no `$CLAIM_ID`
and no final edit -- the review is the pass's only artifact, and the
duplicated-work risk that the claim exists to prevent is accepted deliberately
([`auto-mode.md`](auto-mode.md#write-boundary)).

[Posted at dispatch](../SKILL.md#post-the-in-progress-comment), and it is the one thing that
must **not** go through the reviews endpoint:

```bash
# ✅ an issue comment — leaves a pending review request pending
. "$REVIEW_DIR/state.env"   # first: shell state does not survive between commands
: "${REVIEWED:?not set -- source $REVIEW_DIR/state.env}"
printf 'Reviewing now at %s — code review and QA. Will follow up with both.' "${REVIEWED:0:7}" > $REVIEW_DIR/post-body.md
python3 "$PAYLOAD_TOOL" watermark \
  --body $REVIEW_DIR/post-body.md \
  --output $REVIEW_DIR/post-body.watermarked.md \
  "${WATERMARK_ARGS[@]}"
gh pr comment <n> --body-file $REVIEW_DIR/post-body.watermarked.md

# ❌ never: this fulfils the review request and drops you off the awaiting list
gh pr review <n> --comment --body '...'
```

**It is the pass's only timeline comment, and it is edited forward through two
states** -- the claim at dispatch, and either a pointer at the review here at step 7 or a
retract/delete when no review posts. Each state
replaces the last in the same comment. **A second timeline comment is the failure**, not
the fallback: it costs a notification to restate what the first one said and leaves two
live descriptions of one pass on the page.

`$CLAIM_ID` was captured when the comment was posted. If it is not to hand, find it -- and
match on the body, not only on the author, because your other timeline comments look the
same to `select(.user.login)`:

```bash
gh api repos/{owner}/{repo}/issues/<n>/comments --paginate \
  --jq '.[] | select(.user.login == "<me>") | {id, first: .body[0:60]}'

# state 2 — pointer at the posted review (step 7)
printf '%s' 'Review posted.' > $REVIEW_DIR/post-body.md
python3 "$PAYLOAD_TOOL" watermark \
  --body $REVIEW_DIR/post-body.md \
  --output $REVIEW_DIR/post-body.watermarked.md \
  "${WATERMARK_ARGS[@]}"
gh api repos/{owner}/{repo}/issues/comments/$CLAIM_ID -X PATCH \
  -f body="$(cat $REVIEW_DIR/post-body.watermarked.md)"
```

**When the pass ends without posting a review, the last state is a
retract or a delete, not a pointer:**

```bash
printf '%s' 'Not posting a review on this pass.' > $REVIEW_DIR/post-body.md
python3 "$PAYLOAD_TOOL" watermark \
  --body $REVIEW_DIR/post-body.md \
  --output $REVIEW_DIR/post-body.watermarked.md \
  "${WATERMARK_ARGS[@]}"
gh api repos/{owner}/{repo}/issues/comments/$CLAIM_ID -X PATCH \
  -f body="$(cat $REVIEW_DIR/post-body.watermarked.md)"
# or — no body, no watermark:
gh api repos/{owner}/{repo}/issues/comments/$CLAIM_ID -X DELETE
```

Never phrase this as pointing at a review that does not exist, and never post a second
comment to say the pass is done.

**This is not an exception to the rule that a posted review is superseded rather than
rewritten** ([retraction](re-review.md#if-your-last-review-signed-off-and-should-not-have)
is the sharp case), and the difference is what each artifact carries. A review body holds
findings, counts and sign-offs that the author is working through and the tooling is
reading, so its earlier text stays and gains a line pointing forward. This comment holds a
claim about what is in flight and nothing else -- no findings, no verdict, no marker -- so a
superseded state is worth nothing to anybody and there is nothing in it to be acting on.
**The moment it would carry something actionable, it is the wrong artifact and a review is
the right one.**

**Never put a sign-off marker in it**, not even to say one is coming. Raven reads issue
comments only while unedited, and this one gets edited -- but a trained reviewer's mention
of the marker grants it on the *first* read, before any edit.

## Threads: replying, resolving, unresolving

The GraphQL query that reads thread state is in
[`setup.md`](setup.md#reading-review-threads) -- it runs at setup, so by the time you are
posting you already have the node IDs. These are the write operations.

**Auto mode runs the reply recipe only**, for a matching existing review thread -- **human
or AI reviewer bot**. Resolve and unresolve stay off: those outcomes are approved at Gate 2,
and auto mode has no Gate 2 to approve them at. Status and coverage bots are still never
replied to ([setup's speaker table](setup.md#who-is-speaking-matters-more-than-what-was-said)).

**Classify the first comment's account in this order and stop at the first match** -- a
closed list, with nothing left to judgment:

1. **No author** (a deleted account): not human, and **not replied to**.
2. **A bot**: `author.__typename == "Bot"`, **or** `author.login` ends in `[bot]`, **or**
   `author.login` starts with `btr-` (the machine accounts Workiva's automation runs under;
   the fields above report them as ordinary users). **AI reviewer bots**
   (`copilot-pull-request-reviewer[bot]`, `cursor[bot]` / Bugbot) share the human
   reply-and-dedupe path; **status and coverage bots** (`github-actions[bot]`, any `btr-*`
   account, merge-requirements, codecov, …) do not get replies.
3. **Everything else is human**, including a reviewer whose display name merely sounds automated.

Do not infer the class from tone or content, and do not add logins to rule 2 on your own. This is
the same classification [setup's speaker table](setup.md#who-is-speaking-matters-more-than-what-was-said)
applies in guided mode, so a no-author or `btr-*` thread is never treated as a human reviewer
there either.

**Reply in an existing thread** rather than opening a parallel comment. REST, and it takes
the numeric id of the thread's **first** comment -- not the GraphQL node ID:

**The body carries no identifier, no icon and no aspect tag** when the thread already has
them, and [`posting.md`](posting.md#a-reply-restates-none-of-this) has what a reply is
and the two changes that bring the icon or the `_Blocks:_` line back. **When the matched
thread has no identifier,** mint the next PR-wide id for that mode and lead the reply
with it; icon and aspect tag still stay off.

**A reply is checked before it posts, in both modes.** `assemble` and `verify` only see a
review payload, and a reply is built from thread text that anyone may have written, so
`verify-reply` applies what fits a lone body: a valid watermark, no accidental `@mention` or
issue reference, and no sign-off marker. **In auto mode the body also opens with the
unattended line** -- `Automated review pass (unattended; not reviewed by the invoker):` -- as
its first line, and carries no `_Blocks:_` line, because it posts under the invoker's name
with nobody having read it. A STOP from `verify-reply` means the reply does not post.

```bash
printf '%s' 'Retry covers 5xx now, but the 429 path is still unhandled.' > $REVIEW_DIR/post-body.md
# auto mode: write the unattended line, a blank line, then the reply, in post-body.md
python3 "$PAYLOAD_TOOL" watermark \
  --body $REVIEW_DIR/post-body.md \
  --output $REVIEW_DIR/post-body.watermarked.md \
  "${WATERMARK_ARGS[@]}"
# guided mode:
python3 "$PAYLOAD_TOOL" verify-reply \
  --body $REVIEW_DIR/post-body.watermarked.md
# auto mode -- the flag is yours to pass; the default is guided, which skips the lead-in
# and _Blocks:_ checks:
python3 "$PAYLOAD_TOOL" verify-reply --mode auto \
  --body $REVIEW_DIR/post-body.watermarked.md
gh api repos/{owner}/{repo}/pulls/<n>/comments \
  -X POST -f body="$(cat $REVIEW_DIR/post-body.watermarked.md)" \
  -F in_reply_to=<first_comment_id>

# get that id from REST
gh api repos/{owner}/{repo}/pulls/<n>/comments --paginate \
  --jq '.[] | select(.in_reply_to_id == null) | {id, path, line, user: .user.login}'
```

**Guided mode only — resolve and unresolve** the threads the invoker raised, per the triage
table and the unresolve bar in [`setup.md`](setup.md#thread-triage-on-a-re-review):

```bash
# resolve
gh api graphql -F id='PRRT_kwDO...' -f query='
mutation($id:ID!) { resolveReviewThread(input:{threadId:$id}) { thread { id isResolved } } }'

# unresolve — only per the bar, and always with a reply
gh api graphql -F id='PRRT_kwDO...' -f query='
mutation($id:ID!) { unresolveReviewThread(input:{threadId:$id}) { thread { id isResolved } } }'
```

- **Order matters: post the reply before the state change**, in both directions, so the
  author never gets a notification that something was reopened -- or closed with a reason
  they cannot see -- with no explanation attached.
- **Read the state back when the mutations are done.** Each one returns `isResolved`
  inline, and the [setup query](setup.md#reading-review-threads) re-run gives the whole
  set: the threads now resolved must match the approved outcomes exactly, with nothing
  extra. **A mutation you did not check is one you did not make** -- these are the calls
  that fail silently, because nothing downstream reads them.
- **`Could not resolve to a node`** means the ID is a comment ID rather than a thread ID.
  Re-run the query in `setup.md` and use `reviewThreads.nodes[].id`.
- Never touch another reviewer's thread, even one you agree with. Every resolve, unresolve
  and reply was approved at Gate 2 alongside the findings.
