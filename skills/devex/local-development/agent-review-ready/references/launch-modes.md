# Launch modes

Set `launch_mode` in the config to `zellij` or `iterm`; it is written into your claim reply.

## Zellij (cron, one cycle per run)

Run `watch.py --once --config ~/.agent-review-ready/config.json` every 5 minutes (cron or a loop). Each run
holds `watch.lock` (15 minute TTL); an overlapping run exits 3 without output. Every job line on stdout starts a
worker session, for example a Zellij tab that runs Claude with the job JSON and this skill.
Jobs from `--once` are created `reviewing`, so a bare `next-job` returns nothing; the worker must run
`next-job --job <job_id>` (the id on its job line) to confirm the claim and pin the head sha.

## iTerm pane (long running)

Run `watch.py --loop` in a pane. It polls every `poll_interval_seconds` (at most 600), re-emits an un-acked job each
cycle, and with `notify: true` shows a macOS notification once per new job through `osascript`. A Claude session in
another pane calls `next-job` to take the oldest queued job; an empty stdout means nothing is queued. On a 429 the
loop sleeps for Retry-After (capped at 300 s) and continues; other Baymax or network failure is logged, backed off (up to 10 minutes) and the loop continues. Only `--once`
exits 4 on those failures.

### One worker pane per job (`dispatch.py`)

To keep the watching pane free while reviews run, start the dispatcher in a plain iTerm pane instead of
`watch.py --loop`:

```
python3 ~/.claude/skills/agent-review-ready/scripts/dispatch.py --workdir ~/pr-review/agent-ready-session
```

It runs `watch.py --loop` itself and, for each new job line, opens a new iTerm pane (`--layout tab` for a tab) that
`cd`s to `--workdir` and starts `claude` with a prompt naming the job. The worker runs `next-job --job <job_id>`, then
the skill's "Handling a job" steps for that job only, so its Post / Edit / Discard question (or the dialog) and its
`post`/`ack` permission prompts appear in that pane. Several reviews can run at once.

- Run it outside Claude. It calls `osascript`, which the review session's deny rules block, and it never reads PR
  content, so it needs no model.
- `--loop` re-prints an un-acked job every cycle, so the dispatcher opens one worker per `job_id` and records the ids
  in `<state_dir>/dispatched.txt`, which keeps a restart from opening a second worker for the same job. A stalled job
  comes back as `<job_id>#2` and gets one new worker. If a pane fails to open, the id is not recorded and the next
  cycle tries again.
- Workers need permission prompts: the `post` and `ack` prompts are the session gate. `--claude` (default `claude`)
  accepts only the `claude` command (or a path to it) plus `--model <name>` and `--verbose`, since other flags
  (`--allowedTools`, `--settings`, `--permission-mode`, ...) can pre-approve those prompts. The dispatcher resolves
  the command to an absolute path at startup (and refuses to start if it isn't found or its `--help` doesn't list
  `manual`), so a shell alias or function named `claude` in the pane's shell can't add flags. Every worker starts with
  `--permission-mode manual`, which needs Claude Code 2.1.283 or later: from that version a session with no mode set
  starts in auto mode, where a classifier can approve `post` and `ack`, and the flag outranks `defaultMode` in any
  settings file. The dispatcher also refuses to start if the `--workdir` project's `.claude/settings.json` or
  `.claude/settings.local.json` sets `permissions.defaultMode` to anything but `default` or `manual`. Put the
  hardening from SKILL.md setup step 3 in the settings of the `--workdir` project, or in your user settings.
- The dispatcher does not check `permissions.allow` rules or hooks in any settings file (workdir, parent, user or
  managed). An allow rule that matches `watch.py post` or `watch.py ack`, a broad one such as `Bash(python3:*)`, or a
  `PreToolUse` hook that returns `"permissionDecision": "allow"` approves them without a prompt and removes the gate.
  Keep such rules and hooks out of every settings layer the workers load.
- Workers run every `watch.py` command with the default config path, so the dispatcher refuses any `--config` other
  than `~/.agent-review-ready/config.json`.
- Workers don't inherit the dispatcher's environment: any `AGENT_REVIEW_READY_*` variables the watcher uses must also
  be set in the shell that new iTerm panes start, or workers talk to a different Baymax or state than the watcher.
- `--stdin` reads job lines from stdin (`watch.py --loop | dispatch.py --stdin`). The piped watcher must use the
  default config. If the dispatcher exits, stop the piped watcher too: it only notices on its next job print, after
  it has claimed that PR. `--dry-run` needs `--stdin`: it
  prints each worker command instead of opening a pane and records nothing. Without `--stdin` it would start the real
  watcher, which claims PRs in the channel, so it is refused.

## Smoke test against Baymax

Run these once against a private test channel before relying on the watcher. Use a second account to post links.

1. Run `/connect-baymax` so `~/.baymax_token` exists, then `chmod 600 ~/.baymax_token`. Point `channel_id` at the test
   channel and make sure the Baymax bot is a member.
2. Post a link to a small open PR as the second account. `watch.py --once` should print one job line, add one
   `claiming:` bot thread reply (via `/api/v1/ask`) and the emoji. Re-run it: no second reply.
3. Run `next-job`, review, `gate-wait --job <id> --findings <file>` (click Post in the dialog), then `post`, then `ack`.
   With `"gate_mode": "session"` skip `gate-wait` and the dialog: run `gate-open --job <id> --findings <file>`, show its
   printed review to the reviewer, ask Post, Edit or Discard, then run
   `post --job <id> --findings <file> --approve-in-session` (approve its permission prompt), then `ack`.
4. Comment `/agent-review-local` as the PR author and run `--once` again for a round 2 job.
5. `release <pr_url>` to clean up: a `released:` reply appears and the emoji goes away.
