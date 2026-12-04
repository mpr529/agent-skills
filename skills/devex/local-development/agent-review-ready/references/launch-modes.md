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
  refuses `--dangerously-skip-permissions`, `bypassPermissions` and `acceptEdits`. Put the hardening from SKILL.md
  setup step 3 in the settings of the `--workdir` project, or in your user settings.
- Workers run `next-job` with the default config path, so use `~/.agent-review-ready/config.json`.
- `--dry-run` prints each worker command instead of opening a pane and records nothing; `--stdin` reads job lines from stdin
  (`watch.py --loop | dispatch.py --stdin`).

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
