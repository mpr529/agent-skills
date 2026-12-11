---
name: agent-review-ready
description: >-
  Watches a team Slack channel through Baymax for PR links, claims a PR for you
  (a bot thread reply plus a team emoji), hands you a review job, gates the
  findings behind a local macOS dialog or your approval in the Claude session,
  posts one GitHub review, and re-reviews
  when the PR author comments /agent-review-local. Use when the user says
  agent-review-ready, wants to auto-claim and review PRs posted in a Slack
  review channel, set up the review watcher, run it in Zellij or an iTerm pane,
  or handle an agent-review-local re-review request.
metadata:
  owner: jeffrudnick-wk
  version: "0.3.0"
---

# agent-review-ready

A stdlib-only Python watcher (`scripts/watch.py`) does all Slack and GitHub plumbing. You (the agent) only
review the PR and call its subcommands. The watcher never runs Claude and never runs PR code. The optional
`scripts/dispatch.py` starts one Claude session per job but never reads PR content.

Slack goes through the Baymax dev REST API with your own Baymax session; there is no Slack token. Reads and
reactions use `POST /api/v1/tools/call`; claim and release replies are posted by the Baymax bot through
`POST /api/v1/ask` with a fixed prompt, and every post is verified by re-reading the thread.

## Setup

1. Run `/connect-baymax` (or `ask-baymax`) to create `~/.baymax_token`, then `chmod 600 ~/.baymax_token`. A token
   with any group or other permission bit makes the watcher exit 1. When Baymax answers 401 the watcher exits 2
   with "Baymax session expired or missing; run /connect-baymax or ask-baymax". The Baymax bot must be in the channel.
2. Copy `agent-review-ready.example.json` to `~/.agent-review-ready/config.json` and fill it in.
   `github_login` defaults to `gh api user`. Review skill names match `[a-z0-9-]+` or `plugin:skill`.
   `AGENT_REVIEW_READY_BAYMAX_BASE` overrides `baymax_base_url`. The bearer token is sent to
   that URL, so the host must be https on `*.wdesk.org`, `*.workiva.com` or `*.workiva.net` (plain http only on
   loopback, for tests); anything else exits 1.

   **Choosing a channel.** `channel_id` has no default and must be set (without it the watcher exits 1). Any team can
   run its own review channel: claims, emoji and `repo_allowlist` are per channel, the Baymax bot must be a member of
   it, and everyone watching one channel must run the same version of this skill. `baymax_base_url`,
   `baymax_token_file` and `baymax_bot_user_id` default to the dev Baymax. If `baymax_base_url` points at a different
   Baymax deployment, set `baymax_bot_user_id` to that deployment's bot user, or no claim reply will match.
3. **Required hardening.** The review agent reads untrusted PR content and has a shell, so the human gate is only
   as strong as its session permissions. Deny rules are best-effort: they cut off the obvious routes but do not
   make injection impossible. Add this to the review session's settings (use your own paths):

   ```json
   {
     "permissions": {
       "allow": [
         "Bash(gh pr view:*)",
         "Bash(gh pr diff:*)",
         "Bash(gh api repos/*:*)"
       ],
       "deny": [
         "Bash(gh pr comment:*)",
         "Bash(gh pr review:*)",
         "Bash(gh pr merge:*)",
         "Bash(gh pr edit:*)",
         "Bash(gh issue:*)",
         "Bash(gh * -X*)",
         "Bash(gh * --method*)",
         "Bash(gh * -f*)",
         "Bash(gh * -F*)",
         "Bash(gh * --field*)",
         "Bash(gh * --raw-field*)",
         "Bash(gh * --input*)",
         "Bash(osascript:*)",
         "Bash(*.agent-review-ready*)",
         "Bash(*<your state_dir>*)",
         "Read(~/.agent-review-ready/**)",
         "Edit(~/.agent-review-ready/**)",
         "Write(~/.agent-review-ready/**)",
         "Read(~/.baymax_token)",
         "Read(<your state_dir>/**)",
         "Edit(<your state_dir>/**)",
         "Write(<your state_dir>/**)"
       ]
     }
   }
   ```

   Run the review session in a mode that prompts for (or refuses) any `gh` form not in the allow list, so only
   the read commands the review needs (`gh pr view`, `gh pr diff`, and `gh api repos/...` GETs) run unattended.
   The deny rules are pattern matches on the command text and are best-effort: they target the common write
   forms (`-X` and attached `-XPOST`, `--method=POST`, `-f`/`-F` including attached `-fbody=x`, `--field`/`--raw-field`,
   `--input`, and other `gh` subcommands such as `gh issue comment`) but are not a complete list. `gh` is not made read-only, and a determined injection may
   find another route to `gh`, to the config and state paths, or to the Baymax token. Do not rely on them. `post`
   also verifies the recorded gate outcome and the findings sha256 before it posts, so edited findings or a
   skipped dialog are refused (exit 5). That check is a guardrail, not a security boundary: the outcome lives in
   `state.json`, which the review agent's user can write, so an agent that can edit that file can forge it. Keep
   `state_dir` and the config out of the review session's reach with the deny rules above. `human_gate` comes
   from the config file only.
4. Start it per `references/launch-modes.md` (Zellij cron with `--once`, an iTerm pane with `--loop`, or
   `scripts/dispatch.py` in an iTerm pane, which runs `--loop` and opens a new pane with its own Claude session for
   each job).

## Scope

macOS only for the dialog gate (`gate_mode: dialog` with `human_gate: true` needs `osascript` and a GUI session; elsewhere `gate-wait` exits 1). `gate_mode: session` has no platform check.
Every reviewer in the channel must run the same version, because claim replies must match the format exactly.

## How claiming works

A claim is a bot reply in the PR message's thread:
`claiming: <github_login> via <zellij|iterm>, skills: <names|none> sha=<head sha> key=<login>-<message ts>-<pr>-<attempt>`.
It counts only if posted by the Baymax bot user and matching exactly. The earliest-ts valid claim after the latest
`released: <key>` note wins. The watcher reads the thread first (adopting its own key, or recording `other` and
posting nothing when an earlier claim exists), posts, re-reads to verify, waits one settle window, re-reads again,
then adds the emoji only if the bot has not already. A human emoji with no claim reply means someone claimed it by
hand, so the watcher skips it. A lost race leaves the emoji and everything else alone.

## Handling a job

Job lines (`agent-review-ready/job/v1`) come from `--once`/`--loop` stdout or `next-job [--job ID]`. Fields:
`job_id`, `kind` review|rereview, `pr_url`, `repo`, `number`, `head_sha`, `base_ref`, `channel`, `thread_ts`,
`claim_ts`, `review_skills`, `human_gate`, `gate_mode` (the mode the job was claimed under; `next-job` prints it), `trigger_comment_id`.

Under `--loop` a job that has not been acked is printed again every cycle while its claim is still `won`, so a
consumer must dedupe by `job_id` (a stalled job returns once more as `<job_id>#2`).

1. `next-job` confirms you still hold the claim (exit 6 means an earlier claim won: stop) and prints the job with the
   PR's `head_sha`, pinned at the first `next-job` for that job: later calls print the same sha and `post` reviews it.
   Under `--once` (zellij) jobs are created `reviewing`, so a bare `next-job` returns nothing: a zellij worker must
   call `next-job --job <job_id>` with the id from its job line.
2. Review the PR at `head_sha` with each listed skill. The diff is available as
   `gh api repos/<o>/<r>/compare/<base_ref>...<head_sha>` for the review skill's own tooling. Run `heartbeat <job_id>`
   during long steps; a job with no heartbeat for 2 hours is re-emitted once (`#2`), then released.
3. Merge results into one findings file `{"body": str, "findings": [{"path","line","side","severity","text"}]}`.
   Findings without a path and integer line go in the review body.
4. No findings: `ack <job_id> --outcome no-findings`. Every skill failed: `ack <job_id> --outcome all-skills-failed`.
5. Otherwise, when the job's `human_gate` is true and its `gate_mode` is `dialog` (both are in the job JSON; for `session` see 5b) run `gate-wait --job <id> --findings <file>`. It opens a detached local
   dialog (Discard / Post, with the job id, PR URL, per-file counts, each finding's text (long ones truncated), the body
   length and the first 1000 characters of the body; anything cut off is marked) and
   returns within 60 s with `post`, `discard`, `timeout` or `pending`. On `pending` rerun the same command with the
   same file; it reattaches. `gate-status --job <id>` prints the outcome immediately (`pending`, `post`, `discard`,
   `timeout`, `expired`). A dialog nobody answers within `gate_timeout_hours` ends as `timeout`.
5b. **Session gate** (needs `gate_mode` `"session"` in both the job JSON and the config; the config default is
   `"dialog"`). Skip `gate-wait`. Run `gate-open --job <id> --findings <file>`. It records an open gate, so the claim
   is not stalled or released while the reviewer decides (`gate_timeout_hours` bounds the wait), and it prints the
   review exactly as `post` will send it (body, then each inline comment with path and line) plus the file's sha256.
   Show the reviewer that output as printed, not a summary or your own rendering, and ask them to Post, Edit or
   Discard. Edit means rewrite the findings file and rerun `gate-open`, which prints it again. On Post run
   `post --job <id> --findings <file> --approve-in-session`, which records the approval and posts in one call. It
   exits 5 unless the file's sha256 equals the one the last `gate-open` recorded, so a file changed after the
   reviewer saw it is never posted. On Discard run `ack <job_id>`. Leave `post` and `ack` out of the session's
   allow list so each one raises a permission prompt: that prompt is the human gate. With permission prompts off,
   auto-accept or auto mode the gate is gone, so do not use session mode there. From Claude Code 2.1.283 a session
   with no mode set starts in auto mode, so start it with `claude --permission-mode manual`.
   **Known limit:** the script prints the review, but the session relays it, so the reviewer trusts that the agent
   showed the output unaltered. Dialog mode has no such step, since `gate-run` renders the dialog itself. If either
   side says `dialog` the flag and `gate-open` exit 1; on an ungated job (`human_gate: false`) the flag is ignored.
   Posted text has approval phrases ("sign-off", "+1", "+10", "QA+1", "Security+1") bracketed so it cannot read as an approval to a bot.
6. On `post` (dialog mode, or an ungated job) run `post --job <id> --findings <file>`: one GitHub review (`event=COMMENT`, pinned to the job's
   `head_sha`, hidden marker so reruns never double-post). It prints the review URL, then posts one bot reply in the claim's Slack thread, `reviewed: <job_id> <review link|repo#n> (COMMENT, <k> inline: <counts>)`; that reply is best effort, so a failure is logged and `post` still exits 0 (running `post` again retries it). The reply can take up to ~5 minutes after the URL prints, so run `post` with an explicit timeout of 5 minutes or more (a 2-minute tool default would kill it; the round is already recorded, and running `post` again retries the reply). Then `ack <job_id>`. In session mode `post --approve-in-session` from 5b already
   posted, so skip this step and only `ack`.
7. `release <pr_url>` abandons a claim: it posts `released: <key>` and removes the emoji unless another live claim
   exists. A released PR is reclaimed when any newer top-level channel message links it; the old thread is not reclaimed.

**Say where the review came from.** `post` adds an "Agent-generated review (agent-review-ready)" footer on its own.
Agents post only through `post`. This note is for a human who posts a review by hand (for example `gh api` with
findings merged by hand): that route has no gate, no `head_sha` pin and no job marker, so afterwards run `ack <job_id>`
for the job, and do not run `post` for it (it would not see the hand-posted review and would post a second one).
End a hand-posted body with the same attribution so other teams can see the process in use and find it:
`_Triggered by the [agent-review-ready](https://github.com/Workiva/agent-skills/tree/master/skills/devex/local-development/agent-review-ready) process: an agent review of this PR, approved by the reviewer before posting._`
Only say "approved by the reviewer" when a human did approve it.

Skills that need a checkout or write to the repo (for example `pr-prepare`) cannot be used in `review_skills`.

## Exit codes

0 ok, 1 config or usage, 2 Baymax 401/403, 3 another watcher holds the lock, 4 Baymax or network failure (5xx, 429; `--loop` logs these, backs off and keeps going),
5 post refused (gate not passed), 6 yielded to an earlier claim or the claim is no longer active (`gate-wait`,
`gate-open`, `gate-status` or `post` on a released, done or missing claim, or with a job id that is no longer the claim's current job), 7 post failed (the findings file is kept),
8 `state.json` corrupt or of an unknown version (copied to `state.json.bad-<ts>`, never reset).

## Tests

`python3 -m pytest tests/agent-review-ready -q` runs offline against a local Baymax stub, a fake `gh` and a fake
`osascript`.
