---
name: agent-review-ready
description: >-
  Watches a team Slack channel for PR links, claims a PR for you (thread reply
  plus a team emoji), reviews its diff with your own review skills, sends you
  the findings in a Slack DM for approval, posts one GitHub review, and
  re-reviews when the PR author comments /agent-review-local. Use when the user
  says agent-review-ready, wants to auto-claim and review PRs posted in a Slack
  review channel, set up the review watcher, run the watcher in Zellij or an
  iTerm pane, or handle an agent-review-local re-review request.
metadata:
  owner: jeffrudnick-wk
  version: "0.1.0"
---

# agent-review-ready

A stdlib-only Python watcher (`scripts/watch.py`) does all Slack and GitHub plumbing. You (the agent) only
review diffs and call its subcommands. The watcher never runs Claude and never runs PR code.

## Setup

1. Create a Slack user token (`xoxp-`, scopes `channels:history`, `channels:read`, `chat:write`, `reactions:read`,
   `reactions:write`, `im:write`, `im:history`; use the `groups:*`/`mpim:*` variants for private channels). Put it in a
   file readable only by you (`chmod 600`; the watcher warns otherwise). Bot tokens are rejected at config load
   (exit 1).
   **Required hardening:** the review agent reads untrusted diffs and has a shell, so the human gate is only as
   strong as its session permissions. Add this to the settings of the session that runs the review agent (replace
   the token path with yours; `state_dir` defaults to the directory in your config):

   ```json
   {
     "permissions": {
       "deny": [
         "Bash(gh:*)",
         "Read(~/.config/agent-review-ready/**)",
         "Edit(~/.config/agent-review-ready/**)",
         "Write(~/.config/agent-review-ready/**)",
         "Read(<path to your token file>)",
         "Read(<your state_dir>/**)",
         "Edit(<your state_dir>/**)",
         "Write(<your state_dir>/**)"
       ]
     }
   }
   ```

   `watch.py` runs `gh` itself, so the agent needs no `gh` access of its own. Denying `Bash(gh:*)` outright is
   deliberate: `gh api` write calls can be written in forms a pattern cannot match (`--method`, or `-f`, which
   implies POST). The agent posts only through `watch.py post`. Without these rules a prompt injection in a PR
   could flip `human_gate` or post a review directly.
2. Copy `agent-review-ready.example.json` to `~/.config/agent-review-ready/config.json` and fill it in. Review
   skills are plain names (`[a-z0-9-]+`); a plugin skill `plugin:skill` needs a `review_skill_labels` entry giving
   a `[a-z0-9-]+` label. `gh` must be logged in.
3. Start it per `references/launch-modes.md` (Zellij cron with `--once`, or an iTerm pane with `--loop`).

## Scope

macOS only (it uses `osascript` notifications), launched from Zellij or iTerm. Every reviewer in the channel must run
the same version, because claim replies must match the format exactly. The gate DM and thread notes are sent from
your own Slack user, so they do not notify you. With `notify` on, the watcher raises a macOS notification when a
new job is ready and when a gate DM is posted (also in `--once` mode); a gate expires after 24 h.
Posted reviews end with an agent-generated notice and a hidden per-job marker used to recognise the watcher's own review.

## What the watcher does

- Claims a top-level message's PR links (allowlisted repos, open, non-draft, not a fork, not yours) by replying
  `claiming: <@YOU> via (zellij|iterm), skills: (none|a,b)` and adding the emoji. The earliest valid reply wins; a
  20 s settle window and a re-read decide. A loser deletes its own reply.
- Writes a job (`agent-review-ready/job/v1`) as one JSON line on stdout (`--once`/`--loop`) or via `next-job`.
- After a review it DMs you the findings. Only an exact `post` or `discard` from you counts; anything else is
  re-asked. Posting is refused (exit 5) unless the gate passed for the same findings file.
- Posts one GitHub review (`event=COMMENT` pinned to the job's `head_sha`) and re-reviews when the PR author
  comments exactly `/agent-review-local` on the first line.

## Handling a job

For each job line (fields: `job_id`, `kind` review|rereview, `pr_url`, `repo`, `number`, `head_sha`,
`review_skills`, `bundle_dir`, `human_gate`):

1. `python3 scripts/watch.py prepare-diff --job <job_id>` prints the bundle dir with `pr.diff` (pinned to
   `head_sha`) and `meta.json`. Do not check out the PR or read the working tree.
2. Run each listed review skill against the bundle only. Pass the bundle dir; skills must read `pr.diff` and
   `meta.json` and nothing else. Run `heartbeat <job_id>` during long steps (a job without a heartbeat for 2 hours
   is re-emitted once, then released).
3. Merge results into one findings file, `{"body": str, "findings": [{"path", "line", "side", "severity", "text"}]}`.
   Findings without a path and integer line go in the review body.
4. No findings: `ack <job_id> --outcome no-findings`. Every skill failed: `ack <job_id> --outcome all-skills-failed`.
   Neither posts a review; each writes a thread note.
5. Otherwise, when the job's `human_gate` is true, `gate-wait --job <id> --findings <file>`; the last stdout line is `post`, `discard` or `timeout`.
   With `human_gate` false skip `gate-wait` and go straight to `post`. On `post`, run `post --job <id> --findings <file>`; it prints the review URL. Then `ack <job_id>`.
6. `release <pr_url>` abandons a claim (deletes your reply, removes the emoji you added).

Unsupported review skills: skills that need a checkout or write to the repo (for example `pr-prepare`) cannot run
here because the review is diff-only. Leave them out of `review_skills`.

## Exit codes

0 ok, 1 config or usage, 2 Slack auth or scope, 3 another watcher holds the lock (quiet), 4 Slack or network
failure, 5 post refused by the gate, 6 yielded to an earlier claim (stop work on that job), 7 post retries
exhausted (the findings file is kept).

## Tests

`python3 -m pytest tests/agent-review-ready -q` runs offline against a local Slack stub and a fake `gh`.
