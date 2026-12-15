---
name: agent-router
description: Picks the model for the first prompt of a new task by the kind of work it is, then passes the prompt through unchanged. Use at the start of a non-trivial task, before choosing a model or starting a subagent. Not for follow-up turns inside a task that is already routed, and not when the user opts out with /no-route or "no subagents".
metadata:
  owner: ryanburgett-wk
  backup_owner: "@Workiva/ai-enablement"
  version: "1.0.0"
---

# Agent router

Classify the first prompt of a task once, pick the model for that kind of work, and pass the prompt on unchanged. The router picks a model only. It never picks a skill, a playbook, or a subagent type.

## Steps

1. Read `references/model-table.json`. Its `classes` list gives each work-type class ID with what it is for and not for. Its `fallback` names the class that takes everything else.
2. Pick one class ID from that list, or `unclassified` when none fits. Write a one-sentence reason with no single quote in it. Never invent a class ID.
3. Make one call. Pass the user's turn verbatim on stdin, never as an argument. Quote the heredoc delimiter, and pick one that appears on no line of the turn, such as `TURN_8f3a1c`.

```bash
(cd '<skill-dir>/scripts' && python3 -m router route --class '<class-id>' --reason '<why>') <<'<UNIQUE_DELIMITER>'
<the user's turn, unchanged>
<UNIQUE_DELIMITER>
```

`<skill-dir>` is this skill's directory. Single quotes keep spaces in the path intact, and a single quote inside the path is written `'\''`. The `cd` into `scripts` is required, because `python3 -m` puts the working directory first on `sys.path`, so a `router.py` at the root of the repo would otherwise run in place of this code. Single-quote every value. Double quotes would run `$(...)` and backticks. If no delimiter is safe, write the turn to a file with `mktemp` using the file-write tool, never `cat <<EOF`, pass it with `< "$f"` after the closing parenthesis, and delete the file after the call.

4. Read the JSON the call prints. It holds `model`, `effort`, `fallback`, and `prompt`.
- When `model` is a slug, start a subagent with `model` set to that slug, and give it the `prompt` value unchanged as its task. Check the subagent's task card for the model that ran, and tell the user in one line if it differs.
- When `model` is `inherit`, carry on in this session with the `prompt` value unchanged.

## Rules

- Skip routing and carry on in this session without starting a subagent when the user opts out (for example `/no-route` or `no subagents`).
- The call checks your class ID against the table. Trust its `work_class` and `model` over your pick.
- The `prompt` field is the turn as it arrived. A heredoc ends the turn with one newline, and that newline is part of the value.
- A `fallback` of `unknown_class` means the class ID was not in the table, so the call used `inherit`.
- If the call exits non-zero, carry on in this session and tell the user in one line that routing failed.
- Do not copy the table into your reply, and do not route a follow-up turn.
