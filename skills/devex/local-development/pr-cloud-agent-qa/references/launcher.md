# Launching the Cloud Agent

You're a launcher: you're not in a Cursor Cloud Agent. Start one that does the QA, give the user its URL, and stop. Don't QA, serve anything, or comment on the PR yourself.

```bash
QA_REQUESTER_GITHUB=<login> "<this skill's directory>/scripts/launch-cloud-agent.sh" <pr-url> [model-id]
```

- `<this skill's directory>` holds this skill's `SKILL.md`, e.g. `~/.cursor/skills/pr-cloud-agent-qa/` or `~/.claude/skills/pr-cloud-agent-qa/`.
- `<login>` is the GitHub login of the user you're working for, so the results comment @mentions them and they get notified. Get it from the GitHub MCP `get_me` tool, or `gh api user --jq .login`. If neither works, leave `QA_REQUESTER_GITHUB=<login>` off; the script falls back to `git config github.user`, and the comment just won't mention anyone.
- If the user gave setup hints for the run (a flag to turn on, a test account to use, what to focus on), pass them as `QA_EXTRA_INSTRUCTIONS="<hints>"`.

The Cloud Agent downloads both skills from `Workiva/agent-skills` at one ref, `master` unless `QA_SKILLS_REF` names a branch, tag or commit, so it always runs a matching pair. The script also puts this skill and the `pr-browser-qa` installed next to it in the agent's prompt, as the fallback if that download fails; it ignores any other installed copy. Both are in the `pr-cloud-agent-qa` plugin, or install the `skills/devex/local-development` folder. If it warns that `pr-browser-qa` isn't next to this skill, the launch still goes ahead; mention the warning in your reply.

**Getting the Cloud Agent running is the whole job, so don't give up on it easily.** Telling the user it didn't start is a last resort, only after the retries below are used up, or for an error that waiting won't fix.

## What the launcher needs

- **A shell with network access.** The script runs `bash`, `curl`, `jq` and `git`, and calls `api.cursor.com` and `github.com`. If you're in a mode that can't run shell commands (Cursor's Ask or Plan mode, or a read-only mode elsewhere), ask the user to switch to an agent mode. If a sandbox blocks network access, ask for this one command to run with network access or outside the sandbox, rather than giving up.
- **A Cursor API key** in `CURSOR_API_KEY`. If the script exits with code 3, the key isn't set in the shell you ran it from. Tell the user to:
  1. Create a key at [cursor.com/dashboard/api](https://cursor.com/dashboard/api).
  2. Export it in their shell profile, e.g. `export CURSOR_API_KEY=...` in `~/.zshrc`.
  3. Restart whatever runs you, so its shells pick up the variable. In the Cursor IDE, that means quitting and reopening the IDE, not just opening a new chat. In the Cursor CLI or Claude Code, it means a new session from a new terminal.

  Don't ask them to paste the key into chat.

## Run it in the background

With rate limits, the script can take up to 45 minutes, longer than most agents let a foreground command run. Start it in the background and wait on its output until it prints the JSON with the agent's `url`, or exits:

- **Cursor (CLI or IDE):** start it with `block_until_ms: 0`, then wait with `AwaitShell` and a pattern on `"url"`.
- **Claude Code:** start it with the Bash tool's `run_in_background: true`, then check its output with `BashOutput` until the JSON appears.
- **Any other agent,** or if those don't work: detach it and poll a log file with short commands.
  ```bash
  nohup bash -c '"<this skill's directory>/scripts/launch-cloud-agent.sh" <pr-url>; echo "launcher exit code: $?"' \
    > /tmp/pr-cloud-agent-qa-launch-<number>.log 2>&1 &
  tail -n 20 /tmp/pr-cloud-agent-qa-launch-<number>.log   # repeat every minute or so until the exit code line appears
  ```

## How the script behaves

- **Model:** defaults to `claude-opus-5-5`. Only pass another id if the user asked for one; `launch-cloud-agent.sh --list-models` lists the valid ids.
- **Rate limits:** GitHub often rate-limits Cursor for a whole org for several minutes. The script retries in rounds for up to 45 minutes (`QA_LAUNCH_MAX_WAIT`, in seconds), falling back to launching on the PR's head commit with `startingRef`, and prints a line per round. Tell the user it's waiting out a GitHub rate limit, then keep waiting.
- **Exit code 4:** still rate-limited after 45 minutes. Run it again, once. Only if that run also exits with 4, tell the user the launch failed, with the last API error.
- **Exit code 1:** an error waiting won't fix, such as an invalid model, a PR that doesn't exist, or a missing `pr-browser-qa`. Read the error and fix what you can (pick a valid id from `--list-models`, correct the PR URL). If you can't, tell the user the error and stop.
- **Exit code 2:** bad arguments, e.g. not a PR URL, or a requester login that isn't a GitHub login.
- **Result:** it prints the new agent's `id` and `url`, and whether it fell back to `startingRef`. Reply with the URL, say that the agent will post the results on the PR, and stop.
- **Prompt:** the in-progress comment credits the requester as `git config user.name`, or `QA_REQUESTED_BY` if set, and the results comment @mentions `QA_REQUESTER_GITHUB`. `--print-prompt <pr-url>` prints exactly what the script would send, without launching anything.
