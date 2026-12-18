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
2. Pick one class ID from that list, or `unclassified` when none fits. Never invent a class ID.
3. Run `mktemp -d` to create a private temporary directory (`<tmp-dir>`) for this call.
4. Using the file-write tool (never a shell command, heredoc, or `echo`), write the user's turn verbatim to `<tmp-dir>/turn.txt` and write `{"class": "<class-id>", "reason": "<one-sentence reason>"}` to `<tmp-dir>/proposal.json`. Never put the turn, class, or reason in a shell command.
5. Make one call passing both file paths, then delete `<tmp-dir>` (`rm -rf '<tmp-dir>'`):

```bash
(cd '<skill-dir>/scripts' && python3 -m router route --turn-file '<tmp-dir>/turn.txt' --proposal-file '<tmp-dir>/proposal.json')
```

`<skill-dir>` is this skill's directory. Single-quote both `<skill-dir>` and `<tmp-dir>`: single quotes keep spaces in paths intact, and a single quote inside either path is written `'\''`. The `cd` into `scripts` is required, because `python3 -m` puts the working directory first on `sys.path`, so a `router.py` at the root of the repo would otherwise run in place of this code. Single-quote every value; double quotes would run `$(...)` and backticks.

6. Read the JSON the call prints. It holds `model`, `effort`, `fallback`, and `prompt`.
- When `model` is a slug, start a subagent with `model` set to that slug, and give it the `prompt` value unchanged as its task. Check the subagent's task card for the model that ran, and tell the user in one line if it differs (a personal Anthropic or Google API key in Cursor pins subagents to the parent model, and a personal Google key also hides Gemini models from the subagent list).
- When `model` is `inherit`, carry on in this session with the `prompt` value unchanged.

## Rules

- Skip routing and carry on in this session without starting a subagent when the user opts out (for example `/no-route` or `no subagents`).
- The call checks your class ID against the table. Trust its `work_class` and `model` over your pick.
- The `prompt` field is the turn byte for byte as read from `--turn-file`.
- A `fallback` of `unknown_class` means the class ID was not in the table, so the call used `inherit`.
- If the call exits non-zero, carry on in this session and tell the user in one line that routing failed.
- Do not copy the table into your reply, and do not route a follow-up turn.
