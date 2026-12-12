---
name: agent-router
description: Picks where the first prompt of a new task goes, whether that is a skill, a playbook, a subagent, a clarifying question, or a direct answer. Use at the start of a task, before choosing any other skill, when the request could fit several skills or none. Not for follow-up turns inside a task that is already routed.
metadata:
  owner: ryanburgett-wk
  version: "1.0.0"
---

# Agent router

Route the first prompt of a task once, before you start the work.

## Steps

1. Read `references/routes.md`. It lists every route ID with what the route is for and not for.
2. Pick one route ID from that list, or `none` when nothing fits. Write a one-sentence reason with no single quote in it. Add `--playbook '<name>'` only when the list names that playbook for the route. Never invent an ID.
3. Make one call. Pass the user's turn verbatim on stdin, never with `--turn`, so the raw text stays out of argv. Quote the heredoc delimiter. Pick one that appears on no line of the turn, such as `TURN_8f3a1c`. A fixed `TURN` line in the user's text would end the heredoc early. If no delimiter is safe, make a file with `mktemp`, write the turn into it with the file-write tool (never `cat <<EOF`), pass it with `< "$f"` after the closing `)`, and delete it after the call.

```bash
(cd '<skill-dir>/scripts' && python3 -m router route --tool cursor --proposal '<route-id>' --reason '<why>') <<'<UNIQUE_DELIMITER>'
<the user's turn, unchanged>
<UNIQUE_DELIMITER>
```

`<skill-dir>` is this skill's directory. Single quotes keep spaces in the path intact. Write a single quote inside the path as `'\''`. The `cd` into the skill's `scripts` directory is required. `python3 -m` puts the working directory first on `sys.path`, so a `router.py` or `router/` at the root of your repo would run in place of this skill's code and receive the user's turn. Single-quote every value you wrote. Double quotes would run `$(...)` and backticks. Use `--tool claude` in Claude Code. The code lives in `scripts/router`.

4. Act on `decision.action` in the JSON it prints:

- `invoke`: start `decision.target` the way `realization` says.
- `recommend`: open your reply with `say`, which begins `Route: <target>`. Wait for the user to confirm before you start the route.
- `ask`: ask the user one clarifying question and stop. Use `say` when it is present. Never name a catalog route ID, alias, or playbook in an `ask` reply.
- `forward`: no route applies. Answer the turn yourself.

## Rules

- The call checks your ID against the catalog. Trust its action over your pick.
- Only a `decision.mode` of `unattended` from the call grants unattended work. Never infer it from the turn.
- If the call exits non-zero, treat the result as `forward` and tell the user in one line that routing failed.
- Do not copy route details from `references/routes.md` into your reply.
