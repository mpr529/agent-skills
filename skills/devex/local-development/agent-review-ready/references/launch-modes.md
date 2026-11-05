# Launch modes

Set `launch_mode` in the config to `zellij` or `iterm`; it is written into your claim reply.

## Zellij (cron, one cycle per run)

Run `watch.py --once --config ~/.config/agent-review-ready/config.json` every 5 minutes (cron or a loop). Each run
holds `watch.lock` (15 minute TTL); an overlapping run exits 3 without output. Every job line on stdout starts a
worker session, for example a Zellij tab that runs Claude with the job JSON and this skill.

## iTerm pane (long running)

Run `watch.py --loop` in a pane. It polls every `poll_interval_seconds` (at most 600), re-emits an un-acked job each
cycle, and with `notify: true` shows a macOS notification once per new job through `osascript`. A Claude session in
another pane calls `next-job` to take the oldest queued job; an empty stdout means nothing is queued. On a 429 the
loop sleeps for Retry-After (capped at 300 s) and continues; other Slack or network failure exits 4.

## Smoke test against a real channel

1. Use a private test channel and a second account to post a link to a small open PR.
2. `watch.py --once` should print one job line, add a `claiming:` thread reply and the emoji.
3. `prepare-diff`, review, then `gate-wait`; reply `post` in the DM thread; run `post`.
4. Comment `/agent-review-local` as the PR author and run `--once` again for a round 2 job.
5. `release <pr_url>` to clean up.
